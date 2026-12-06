using System;
using System.Collections;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;
using System.Threading.Tasks;
using Robust.Client.ViewVariables;
using Robust.Shared.GameObjects;
using Robust.Shared.IoC;
using Robust.Shared.Network;
using Robust.Shared.ViewVariables;

namespace Content.GmBridge;

public sealed class GmVv
{
    private readonly Dictionary<string, (ViewVariablesRemoteSession Session, INetChannel Channel)> _sessions = new();
    private readonly Dictionary<string, string[]> _traits = new();
    private long _generation;
    private IClientViewVariablesManagerInternal Manager => IoCManager.Resolve<IClientViewVariablesManagerInternal>();
    private INetChannel? Channel => IoCManager.Resolve<IClientNetManager>().ServerChannel;
    private void Check(INetChannel channel, long generation)
    {
        if (!ReferenceEquals(Channel, channel) || _generation != generation)
            throw new InvalidOperationException("VV context changed while waiting. Discard the old result and observe again.");
    }

    private void SafeClose(ViewVariablesRemoteSession session, INetChannel channel)
    {
        if (session.Closed || !ReferenceEquals(Channel, channel)) return;
        try { Manager.CloseSession(session); } catch { /* Disconnect/late native closure must not prevent local invalidation. */ }
    }

    private async Task CloseLate(Task<ViewVariablesRemoteSession> pending, INetChannel channel)
    {
        try { SafeClose(await pending, channel); } catch { }
    }

    public async Task<object?> Open(GmRequest request)
    {
        ViewVariablesObjectSelector selector;
        if (request.String("parent") is { } parent)
        {
            var chain = new List<object>();
            if (request.Has("member")) chain.Add(new ViewVariablesMemberSelector(request.Int("member")));
            if (request.Has("index")) chain.Add(new ViewVariablesEnumerableIndexSelector(request.Int("index")));
            if (chain.Count == 0) throw new ArgumentException("Supply member or index for a child selector.");
            selector = new ViewVariablesSessionRelativeSelector(Resolve(parent).SessionId, chain.ToArray());
        }
        else if (request.String("entity") is { } entity)
        {
            var id = NetEntity.Parse(entity);
            selector = request.String("component") is { } component
                ? new ViewVariablesComponentSelector(id, component) : new ViewVariablesEntitySelector(id);
        }
        else if (request.String("system") is { } system) selector = new ViewVariablesEntitySystemSelector(system);
        else if (request.String("ioc") is { } ioc) selector = new ViewVariablesIoCSelector(ioc);
        else selector = new ViewVariablesPathSelector(request.Required("path"));

        var channel = Channel ?? throw new InvalidOperationException("Not connected to a server.");
        var generation = _generation;
        var pending = Manager.RequestSession(selector);
        ViewVariablesRemoteSession session;
        try { session = await pending.WaitAsync(TimeSpan.FromSeconds(20)); }
        catch { _ = CloseLate(pending, channel); throw; }
        var handle = Guid.NewGuid().ToString("N");
        ViewVariablesBlobMetadata metadata;
        try
        {
            Check(channel, generation);
            metadata = await Manager.RequestData<ViewVariablesBlobMetadata>(session, new ViewVariablesRequestMetadata()).WaitAsync(TimeSpan.FromSeconds(20));
            Check(channel, generation);
        }
        catch { SafeClose(session, channel); throw; }
        _sessions.Add(handle, (session, channel));
        _traits.Add(handle, metadata.Traits.Select(x => x.ToString() ?? "").ToArray());
        return new { handle, type = metadata.ObjectType, prettyType = metadata.ObjectTypePretty,
            text = metadata.Stringified, traits = metadata.Traits.Select(x => x.ToString()).ToArray() };
    }

    private ViewVariablesRemoteSession Resolve(string handle) => _sessions.TryGetValue(handle, out var entry) && !entry.Session.Closed && ReferenceEquals(Channel, entry.Channel)
        ? entry.Session : throw new ArgumentException("VV handle is closed or stale. Open it again.");

    public async Task<object?> Data(GmRequest request)
    {
        var channel = Channel ?? throw new InvalidOperationException("Not connected.");
        var generation = _generation;
        var result = await ReadData(request).WaitAsync(TimeSpan.FromSeconds(20));
        Check(channel, generation);
        return result;
    }

    private async Task<object?> ReadData(GmRequest request)
    {
        var handle = request.Required("handle");
        var session = Resolve(handle);
        var kind = request.String("kind") ?? "members";
        GmVvCapabilities.Require(_traits[handle], kind);
        switch (kind)
        {
            case "members":
                var members = await Manager.RequestData<ViewVariablesBlobMembers>(session, new ViewVariablesRequestMembers());
                return members.MemberGroups.Select(g => new { group = g.groupName,
                    members = g.groupMembers.Select(m => new { index = m.PropertyIndex, m.Name, m.Type, m.TypePretty, m.Editable, value = Value(m.Value) }).ToArray() }).ToArray();
            case "components":
                return (await Manager.RequestData<ViewVariablesBlobEntityComponents>(session, new ViewVariablesRequestEntityComponents())).ComponentTypes;
            case "validComponents":
                return (await Manager.RequestData<ViewVariablesBlobAllValidComponents>(session, new ViewVariablesRequestAllValidComponents())).ComponentTypes;
            case "prototypes":
                return (await Manager.RequestData<ViewVariablesBlobAllPrototypes>(session, new ViewVariablesRequestAllPrototypes(request.String("variant") ?? "entity"))).Prototypes;
            case "enumerable":
                var from = Math.Max(0, request.Int("from"));
                var values = await Manager.RequestData<ViewVariablesBlobEnumerable>(session,
                    new ViewVariablesRequestEnumerable(from, from + Math.Clamp(request.Int("limit", 40), 1, 200) - 1, request.Bool("refresh", true)));
                return values.Objects.Select(Value).ToArray();
            default: throw new ArgumentException("Use members, components, validComponents, prototypes or enumerable.");
        }
    }

    public object Modify(GmRequest request)
    {
        object? value = request.Body.TryGetProperty("value", out var data) ? JsonValue(data) : null;
        var session = Resolve(request.Required("handle"));
        request.Effect.Mark();
        Manager.ModifyRemote(session, new object[] { new ViewVariablesMemberSelector(request.Int("member")) }, value, request.Bool("reinterpret"));
        return new { dispatched = true, verify = "Read vv.data again; native ModifyRemote has no completion receipt." };
    }

    private static object? JsonValue(JsonElement value) => value.ValueKind switch
    {
        JsonValueKind.Null => null, JsonValueKind.True => true, JsonValueKind.False => false,
        JsonValueKind.String => value.GetString(), JsonValueKind.Number when value.TryGetInt32(out var number) => number,
        JsonValueKind.Number => value.GetDouble(),
        _ => throw new ArgumentException("Use a scalar value, a native VV path serializer, or the existing VV UI for complex values."),
    };

    private static object? Value(object? value)
    {
        if (value == null || value is string or bool or byte or short or int or long or float or double or decimal) return value;
        if (value is ViewVariablesBlobMembers.PrototypeReferenceToken prototype)
            return new { kind = "prototype", prototype.ID, prototype.Variant, text = prototype.Stringified };
        if (value is ViewVariablesBlobMembers.ReferenceToken reference) return new { kind = "reference", text = reference.Stringified };
        if (value is IEnumerable enumerable) return enumerable.Cast<object?>().Take(200).Select(Value).ToArray();
        return new { type = value.GetType().Name, text = value.ToString() };
    }

    public void Close(string handle)
    {
        var session = Resolve(handle);
        var channel = _sessions[handle].Channel;
        _sessions.Remove(handle);
        _traits.Remove(handle);
        SafeClose(session, channel);
    }

    public void Clear()
    {
        var entries = _sessions.Values.ToArray();
        _generation++;
        _sessions.Clear();
        _traits.Clear();
        foreach (var entry in entries) SafeClose(entry.Session, entry.Channel);
    }
}
