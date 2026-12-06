using System;
using System.Collections.Generic;
using System.Linq;
using Content.Client.Actions;
using Content.Client.Alerts;
using Content.Client.Examine;
using Content.Client.Silicons.StationAi;
using Content.Client.UserInterface.Systems.Chat;
using Content.Shared.Actions.Components;
using Content.Shared.Chat;
using Content.Shared.IdentityManagement;
using Content.Shared.Mobs;
using Content.Shared.Mobs.Components;
using Content.Shared.Movement.Components;
using Content.Shared.Power.EntitySystems;
using Content.Shared.Silicons.Laws.Components;
using Content.Shared.Silicons.StationAi;
using Content.Shared.Wall;
using Robust.Client.GameObjects;
using Robust.Client.Graphics;
using Robust.Client.UserInterface;
using Robust.Shared.Map.Components;
using Robust.Shared.Physics;

namespace Content.StationAiBridge;

public sealed partial class StationAiBridgeSystem
{
    [Dependency] private readonly IUserInterfaceManager _ui = default!;
    [Dependency] private readonly IEyeManager _eye = default!;
    [Dependency] private readonly SharedMapSystem _maps = default!;
    [Dependency] private readonly SharedTransformSystem _xforms = default!;
    [Dependency] private readonly StationAiVisionSystem _vision = default!;
    [Dependency] private readonly StationAiSystem _stationAi = default!;
    [Dependency] private readonly SharedPowerReceiverSystem _power = default!;
    [Dependency] private readonly UserInterfaceSystem _bui = default!;
    [Dependency] private readonly ExamineSystem _examine = default!;
    [Dependency] private readonly ActionsSystem _actions = default!;
    [Dependency] private readonly ClientAlertsSystem _alerts = default!;

    private ChatUIController? _chat;
    private EntityUid? _rootAi;
    private readonly HashSet<Vector2i> _visibleTiles = new();
    private readonly HashSet<EntityUid> _observedEntities = new();
    private readonly BridgeHandles _handles = new();
    private readonly BridgeStorage _storage = new();
    private string _lawFingerprint = "";
    private object? _lastLaws;
    private double _lastLawPoll;

    private void HookChat()
    {
        if (_chat != null) return;
        _chat = _ui.GetUIController<ChatUIController>();
        _chat.MessageAdded += OnChat;
    }

    private void OnChat(ChatMessage message)
    {
        const ChatChannel allowed = ChatChannel.Local | ChatChannel.Whisper | ChatChannel.Radio | ChatChannel.Emotes |
            ChatChannel.Notifications | ChatChannel.Damage | ChatChannel.Visual | ChatChannel.Server;
        if (message.HideChat || (message.Channel & allowed) == 0 ||
            (message.Channel & (ChatChannel.AdminRelated | ChatChannel.OOC | ChatChannel.LOOC | ChatChannel.Dead)) != 0)
            return;
        Emit("chat", new { channel = message.Channel.ToString(), text = message.Message,
            formatted = message.WrappedMessage, sender = message.SenderEntity.ToString() });
    }

    private void Emit(string kind, object? data) => _storage.Append(_journal.Add(kind, data));

    private bool IsEligible(EntityUid? actor)
    {
        if (actor == null || _channel == null || Deleted(actor)) return false;
        if (TryComp<MobStateComponent>(actor, out var state) && state.CurrentState == MobState.Dead) return false;
        if (HasComp<StationAiHeldComponent>(actor))
            return _rootAi == null || actor == _rootAi;
        // The stock server grants this action only while the AI controls a remote body.
        return _rootAi != null && _actions.GetClientActions()
            .Any(a => MetaData(a.Owner).EntityPrototype?.ID == "ActionBackToAi");
    }

    private EntityUid? ViewEntity()
    {
        if (_players.LocalEntity is not { } player) return null;
        if (TryComp<EyeComponent>(player, out var eye) && eye.Target is { } target && !Deleted(target)) return target;
        if (TryComp<RelayInputMoverComponent>(player, out var relay) && !Deleted(relay.RelayEntity)) return relay.RelayEntity;
        return player;
    }

    private object? ReadLaws()
    {
        if (_players.LocalEntity is not { } player || !_bui.IsUiOpen(player, SiliconLawsUiKey.Key, player) ||
            !_bui.TryGetUiState<SiliconLawBuiState>(player, SiliconLawsUiKey.Key, out var state))
            return _lastLaws;
        var fingerprint = string.Join("\n", state.Laws.Select(l => $"{l.Order}:{l.LawIdentifierOverride}:{l.LawString}"));
        if (fingerprint != _lawFingerprint)
        {
            _lawFingerprint = fingerprint;
            _lastLaws = state.Laws.Select(l => new { order = l.LawIdentifierOverride ?? l.Order.ToString(),
                text = Loc.GetString(l.LawString) }).ToArray();
            Emit("laws", _lastLaws);
        }
        return _lastLaws;
    }

    private object Observe(BridgeRequest request)
    {
        _handles.Begin(Now);
        _observedEntities.Clear();
        var scene = ReadScene();
        var actions = _actions.GetClientActions().Select(a => new
        {
            id = _handles.Add(a.Owner, MetaData(a.Owner).EntityName), name = MetaData(a.Owner).EntityName,
            enabled = a.Comp.Enabled, toggled = a.Comp.Toggled,
            targeted = HasComp<TargetActionComponent>(a.Owner),
        }).ToArray();
        var view = ViewEntity();
        return new
        {
            status = Status(), snapshot = _handles.Snapshot, at = DateTimeOffset.UtcNow,
            view = view is { } v ? new { entity = GetNetEntity(v).ToString(), parent = GetNetEntity(Transform(v).ParentUid).ToString(),
                x = Transform(v).LocalPosition.X, y = Transform(v).LocalPosition.Y } : null,
            laws = ReadLaws(), lawsWindowOpen = _players.LocalEntity is { } p && _bui.IsUiOpen(p, SiliconLawsUiKey.Key, p),
            scene, actions, ui = ReadUi(),
            events = _journal.Read(request.Long("after")), notes = _session.Notes,
            alerts = _alerts.ActiveAlerts?.Select(a => new { type = a.Key.AlertType?.ToString(), severity = a.Value.Severity }).ToArray(),
            memoryDirectory = _storage.DirectoryPath, storageFailure = _storage.Failure,
        };
    }

    private object[] ReadScene()
    {
        if (_players.LocalEntity is not { } player || ViewEntity() is not { } view) return Array.Empty<object>();
        var bounds = _eye.GetWorldViewbounds();
        var viewXform = Transform(view);
        var ai = HasComp<StationAiHeldComponent>(player);
        _visibleTiles.Clear();
        if (ai && viewXform.GridUid is { } gridUid && TryComp<MapGridComponent>(gridUid, out var grid) &&
            TryComp<BroadphaseComponent>(gridUid, out var broadphase))
            _vision.GetView((gridUid, broadphase, grid), bounds, _visibleTiles);

        var result = new List<object>();
        var query = EntityQueryEnumerator<SpriteComponent, TransformComponent>();
        while (query.MoveNext(out var uid, out var sprite, out var xform))
        {
            if (!sprite.Visible || sprite.ContainerOccluded || sprite.Color.A <= 0 || !sprite.AllLayers.Any(l => l.Visible) ||
                xform.MapID != viewXform.MapID || !bounds.Contains(_xforms.GetWorldPosition(uid))) continue;
            var machineView = false;
            if (ai)
            {
                if (xform.GridUid != viewXform.GridUid || !TryComp<MapGridComponent>(xform.GridUid, out var entityGrid)) continue;
                var tile = _maps.LocalToTile(xform.GridUid.Value, entityGrid, xform.Coordinates);
                machineView = TryComp<StationAiWhitelistComponent>(uid, out var whitelist) && whitelist.Enabled &&
                    (xform.Anchored || HasComp<WallMountComponent>(uid)) && _power.IsPowered(uid);
                if (!_visibleTiles.Contains(tile) && !machineView) continue;
            }
            else if (!_examine.CanExamine(player, uid)) continue;
            _observedEntities.Add(uid);
            var radial = new GetStationAiRadialEvent();
            if (ai && TryComp<StationAiWhitelistComponent>(uid, out var controllable) && controllable.Enabled)
                RaiseLocalEvent(uid, ref radial);
            var position = _xforms.GetWorldPosition(uid);
            result.Add(new
            {
                entity = GetNetEntity(uid).ToString(), name = Identity.Name(uid, EntityManager, player),
                x = position.X, y = position.Y, localX = xform.LocalPosition.X, localY = xform.LocalPosition.Y,
                machineView,
                aiActions = radial.Actions.Select(a => new { id = _handles.Add(new RadialHandle(uid, a.Event.GetType(), a.Tooltip ?? ""),
                    a.Tooltip ?? ""), name = a.Tooltip }).ToArray(),
            });
            if (result.Count >= 600) break;
        }
        return result.ToArray();
    }

    private sealed record RadialHandle(EntityUid Target, Type EventType, string Tooltip);
}
