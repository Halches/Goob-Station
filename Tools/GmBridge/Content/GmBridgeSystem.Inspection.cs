using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Content.Client.Administration.Systems;
using Robust.Shared.Containers;
using Robust.Shared.Network;
using Robust.Shared.Prototypes;

namespace Content.GmBridge;

public sealed partial class GmBridgeSystem
{
    private object Players(GmRequest request)
    {
        var filter = request.String("filter") ?? "";
        return EntityManager.System<AdminSystem>().PlayerList.Where(p => p.Username.Contains(filter, StringComparison.OrdinalIgnoreCase) ||
                p.CharacterName?.Contains(filter, StringComparison.OrdinalIgnoreCase) == true || p.NetEntity.ToString() == filter)
            .Take(Math.Clamp(request.Int("limit", 200), 1, 2000))
            .Select(p => new { username = p.Username, character = p.CharacterName, entity = p.NetEntity?.ToString(), sessionId = p.SessionId.ToString(),
                connected = p.Connected, activeThisRound = p.ActiveThisRound, ghost = p.IsGhost }).ToArray();
    }

    private EntityUid Resolve(string id)
    {
        if (NetEntity.TryParse(id, out var net) && TryGetEntity(net, out var entity) && Exists(entity.Value)) return entity.Value;
        throw new ArgumentException("Entity is not currently transmitted to this client. Use players or a permitted remote VV selector.");
    }

    private object Entity(GmRequest request)
    {
        var id = request.String("entity") ?? (_players.LocalEntity is { } local ? GetNetEntity(local).ToString() : null);
        if (id == null) throw new ArgumentException("Supply entity; the GM has no attached entity.");
        return Describe(Resolve(id));
    }

    private object Describe(EntityUid entity)
    {
        var metadata = MetaData(entity);
        var transform = Transform(entity);
        var containers = new Dictionary<string, string[]>();
        if (TryComp<ContainerManagerComponent>(entity, out var manager))
            foreach (var container in manager.Containers.Values)
                containers[container.ID] = container.ContainedEntities.Select(x => GetNetEntity(x).ToString()).ToArray();
        return new
        {
            entity = GetNetEntity(entity).ToString(), clientUid = entity.ToString(), name = metadata.EntityName,
            prototype = metadata.EntityPrototype?.ID, source = "client-transmitted",
            map = transform.MapID.ToString(), grid = transform.GridUid is { } grid ? GetNetEntity(grid).ToString() : null,
            parent = transform.ParentUid.IsValid() ? GetNetEntity(transform.ParentUid).ToString() : null,
            localX = transform.LocalPosition.X, localY = transform.LocalPosition.Y,
            components = AllComps(entity).Select(c => c.GetType().Name).Order().ToArray(), containers,
        };
    }

    private object Entities(GmRequest request)
    {
        var filter = request.String("filter") ?? "";
        var component = request.String("component");
        var matches = new List<object>();
        var skip = Math.Max(0, request.Int("offset"));
        var limit = Math.Clamp(request.Int("limit", 100), 1, 2000);
        var enumerator = EntityQueryEnumerator<MetaDataComponent, TransformComponent>();
        while (enumerator.MoveNext(out var uid, out var meta, out var transform))
        {
            if (!meta.EntityName.Contains(filter, StringComparison.OrdinalIgnoreCase) &&
                meta.EntityPrototype?.ID.Contains(filter, StringComparison.OrdinalIgnoreCase) != true) continue;
            if (component != null && !AllComps(uid).Any(c => c.GetType().Name == component)) continue;
            if (request.String("map") is { } map && transform.MapID.ToString() != map) continue;
            if (skip-- > 0) continue;
            matches.Add(new { entity = GetNetEntity(uid).ToString(), name = meta.EntityName, prototype = meta.EntityPrototype?.ID,
                map = transform.MapID.ToString(), x = transform.LocalPosition.X, y = transform.LocalPosition.Y });
            if (matches.Count >= limit) break;
        }
        return new { source = "client-transmitted", items = matches.ToArray() };
    }

    private object Prototypes(GmRequest request)
    {
        var filter = request.String("filter") ?? "";
        return _prototypes.EnumeratePrototypes(request.String("kind") ?? "entity")
            .Where(p => p.ID.Contains(filter, StringComparison.OrdinalIgnoreCase)).OrderBy(p => p.ID)
            .Skip(Math.Max(0, request.Int("offset"))).Take(Math.Clamp(request.Int("limit", 200), 1, 2000))
            .Select(p => new { id = p.ID, type = p.GetType().Name }).ToArray();
    }

    private async Task<object?> LoadPrototype(GmRequest request, CancellationToken cancellation)
    {
        RequireCommand("loadprototype");
        var text = request.String("path") is { } path ? GmNative.ReadText(path) : request.Required("text");
        var expected = request.Strings("expectedIds");
        var kind = request.String("kind") ?? "entity";
        var knownBefore = expected.Where(id => _prototypes.TryIndex(_prototypes.GetKindType(kind), id, out _)).ToArray();
        request.Effect.Mark();
        _upload.SendGamePrototype(text);
        if (expected.Length == 0 || knownBefore.Length != 0)
            return new { dispatched = true, expected, knownBefore, verify = "Inspect resulting prototypes/state. Native replacement uploads have no unique acknowledgement." };
        var deadline = GmHost.Now + 20;
        while (GmHost.Now < deadline)
        {
            cancellation.ThrowIfCancellationRequested();
            if (expected.All(id => _prototypes.TryIndex(_prototypes.GetKindType(kind), id, out _)))
                return new GmOutcome("verified", new { expected, kind }, "New requested prototype IDs appeared after native server rebroadcast.");
            await Task.Delay(50, cancellation);
        }
        return new GmOutcome("unknown", new { expected, kind }, "No matching server rebroadcast observed within 20 seconds. Do not blindly upload again.");
    }

    private object UploadResources(GmRequest request) => GmNative.Upload(request.Required("path"), request.Required("relative"));
}
