using System;
using System.Collections.Generic;
using System.Linq;
using System.Numerics;
using Content.Client.Actions;
using Content.Client.Chat.Managers;
using Content.Shared.Actions.Components;
using Content.Shared.Chat;
using Content.Shared.Silicons.StationAi;
using Robust.Client.GameObjects;
using Robust.Client.Graphics.Clyde;
using Robust.Client.Input;
using Robust.Client.UserInterface;
using Robust.Client.UserInterface.Controls;
using Robust.Shared.Input;
using Robust.Shared.Input.Binding;
using Robust.Shared.Map;
using Robust.Shared.Timing;

namespace Content.StationAiBridge;

public sealed partial class StationAiBridgeSystem
{
    [Dependency] private readonly IChatManager _chatManager = default!;
    [Dependency] private readonly InputSystem _gameInput = default!;
    [Dependency] private readonly IGameTiming _timing = default!;
    private readonly BridgeInputLease _inputLease = new();

    private object Capabilities() => new
    {
        apiVersion = 1,
        operations = new[] { "status", "capabilities", "control", "observe", "wait", "act", "screenshot" },
        actionKinds = new[] { "chat", "input", "action", "aiRadial", "examine", "click", "focus", "setText", "key", "pointer", "scroll", "text", "remember" },
        inputFunctions = _input.AllBindings.Select(b => b.Function.FunctionName).Distinct()
            .Where(f => _input.NetworkBindMap.FunctionExists(f) && AllowedFunction(f)).Order().ToArray(),
        maxHoldMs = 1000, snapshotLifetimeSeconds = 30, inactivityPauseSeconds = 60,
    };

    private object? Act(BridgeRequest request) => _session.Execute(request.Required("session"), request.Required("commandId"), Now, () =>
    {
        _handles.Validate(request.Required("snapshot"), Now);
        var kind = request.Required("kind");
        var dispatchStatus = "dispatched";
        switch (kind)
        {
            case "chat":
                var channel = request.String("channel") ?? "local";
                var text = request.Required("text");
                if (text.Length > (_chat?.MaxMessageLength ?? 1000) || text.Contains('\n') || text.Contains('\r'))
                    throw new ArgumentException("Message exceeds the native length limit or contains a newline.");
                if (channel is not ("local" or "radio" or "whisper" or "emote")) throw new ArgumentException("Use local, radio, whisper or emote.");
                if (channel == "radio")
                {
                    var prefix = request.String("radioPrefix") ?? ";";
                    // Native radio selector prefix; prevents arbitrary chat/console channel selection.
                    if (prefix != ";" && (prefix.Length != 2 || prefix[0] != ':' || !char.IsLetter(prefix[1])))
                        throw new ArgumentException("Use ';' or a native :letter radio prefix.");
                    text = prefix + text;
                }
                _chatManager.SendMessage(text, channel switch { "whisper" => ChatSelectChannel.Whisper,
                    "emote" => ChatSelectChannel.Emotes, "radio" => ChatSelectChannel.Radio, _ => ChatSelectChannel.Local });
                break;
            case "input": SendGameInput(request); break;
            case "action": PerformAction(request); break;
            case "aiRadial": dispatchStatus = PerformRadial(request); break;
            case "examine": _examine.DoExamine(ResolveObservedEntity(request.Required("entity"))); break;
            case "click": ClickControl(request); break;
            case "focus": ResolveControl(request).GrabKeyboardFocus(); break;
            case "setText":
                var edit = ResolveControl(request) as LineEdit;
                if (edit is not { Editable: true }) throw new ArgumentException("Use text input for non-LineEdit controls.");
                if (request.Required("text").Length > 8192) throw new ArgumentException("Text is too long.");
                edit.SetText(request.Required("text"), invokeEvent: true);
                break;
            case "key": SendUiKey(request); break;
            case "pointer": MovePointer(request); break;
            case "scroll":
                CheckPointerTarget();
                StationAiBridgeInput.Scroll(new Vector2(Math.Clamp(request.Number("x"), -20, 20), Math.Clamp(request.Number("y"), -20, 20)));
                break;
            case "text":
                if (_ui.KeyboardFocused is not { } focused || Excluded(focused) || focused is not (LineEdit or TextEdit))
                    throw new InvalidOperationException("Focus an observed text field first.");
                var entered = request.Required("text");
                if (entered.Length > 8192) throw new ArgumentException("Text is too long.");
                StationAiBridgeInput.Text(entered);
                break;
            case "remember": _session.Remember($"{DateTimeOffset.UtcNow:O} {request.Required("text")}"); break;
            default: throw new ArgumentException("Unsupported action kind.");
        }
        var receipt = new { commandId = request.Required("commandId"), kind, status = dispatchStatus, at = DateTimeOffset.UtcNow,
            confirmation = "Observe fresh state to confirm the effect; server may reject the action." };
        Emit("action", receipt);
        return receipt;
    });

    private static bool AllowedFunction(string name) => !new[] { "Admin", "Debug", "Console", "Spawn", "Editor" }
        .Any(part => name.Contains(part, StringComparison.OrdinalIgnoreCase));

    private EntityUid ResolveObservedEntity(string netId)
    {
        var uid = _observedEntities.FirstOrDefault(e => !Deleted(e) && GetNetEntity(e).ToString() == netId);
        if (!uid.IsValid()) throw new InvalidOperationException("Entity was not in the latest observation.");
        // Re-evaluate visibility, including camera loss and closed containers, immediately before targeting.
        if (!CurrentlyVisible(uid)) throw new InvalidOperationException("Entity is no longer visible. Observe again.");
        return uid;
    }

    private bool CurrentlyVisible(EntityUid uid)
    {
        var previous = _observedEntities.ToArray();
        _observedEntities.Clear();
        ReadScene();
        var visible = _observedEntities.Contains(uid);
        _observedEntities.Clear();
        foreach (var e in previous) _observedEntities.Add(e);
        return visible;
    }

    private void SendGameInput(BridgeRequest request)
    {
        if (_players.LocalSession is not { AttachedEntity: { } actor } session || ViewEntity() is not { } view)
            throw new InvalidOperationException("No controlled entity.");
        var name = request.Required("function");
        if (!_input.NetworkBindMap.FunctionExists(name) || !AllowedFunction(name)) throw new ArgumentException("Unavailable input function.");
        var function = new BoundKeyFunction(name);
        var target = request.String("entity") is { } id ? ResolveObservedEntity(id) : EntityUid.Invalid;
        var coords = target.IsValid() ? Transform(target).Coordinates : request.Has("x") || request.Has("y")
            ? new EntityCoordinates(Transform(view).ParentUid, Point(request)) : Transform(view).Coordinates;
        void Send(BoundKeyState state)
        {
            if (_players.LocalSession != session || _players.LocalEntity != actor) return;
            _gameInput.HandleInputCommand(session, function, new ClientFullInputCmdMessage(_timing.CurTick, _timing.TickFraction,
                _input.NetworkBindMap.KeyFunctionID(function), coords, _input.MouseScreenPosition, state, target));
        }
        _inputLease.Begin("input/" + name, request.Int("holdMs"), Now, () => Send(BoundKeyState.Down), () => Send(BoundKeyState.Up));
    }

    private void PerformAction(BridgeRequest request)
    {
        var uid = (EntityUid) _handles.Resolve(request.Required("snapshot"), request.Required("id"), Now,
            o => o is EntityUid u && !Deleted(u) ? MetaData(u).EntityName : "",
            o => o is EntityUid u && _actions.GetClientActions().Any(a => a.Owner == u && a.Comp.Enabled));
        var action = Comp<ActionComponent>(uid);
        if (!HasComp<TargetActionComponent>(uid)) { _actions.TriggerAction((uid, action)); return; }
        if (_players.LocalEntity is not { } player) throw new InvalidOperationException("No actor.");
        var target = request.String("entity") is { } id ? ResolveObservedEntity(id) : EntityUid.Invalid;
        var coords = target.IsValid() ? Transform(target).Coordinates :
            new EntityCoordinates(Transform(ViewEntity()!.Value).ParentUid, Point(request));
        var original = new ClientFullInputCmdMessage(_timing.CurTick, _timing.TickFraction,
            _input.NetworkBindMap.KeyFunctionID(EngineKeyFunctions.Use), coords, _input.MouseScreenPosition, BoundKeyState.Down, target);
        var input = new PointerInputCmdHandler.PointerInputCmdArgs(_players.LocalSession, coords,
            _input.MouseScreenPosition, target, BoundKeyState.Down, original);
        var ev = new ActionTargetAttemptEvent(input, (player, Comp<ActionsComponent>(player)), action);
        RaiseLocalEvent(uid, ref ev);
        if (!ev.FoundTarget) throw new InvalidOperationException("Native action rejected the target.");
    }

    private string PerformRadial(BridgeRequest request)
    {
        var handle = (RadialHandle) _handles.Resolve(request.Required("snapshot"), request.Required("id"), Now,
            o => o is RadialHandle r ? r.Tooltip : "", o => o is RadialHandle r && !Deleted(r.Target));
        ResolveObservedEntity(GetNetEntity(handle.Target).ToString());
        var radial = new GetStationAiRadialEvent();
        RaiseLocalEvent(handle.Target, ref radial);
        var option = radial.Actions.FirstOrDefault(a => a.Event.GetType() == handle.EventType && a.Tooltip == handle.Tooltip);
        if (option == null) throw new InvalidOperationException("Radial action changed; observe again.");
        // Open the same BUI as the native alternative verb, then send its existing predicted message.
        if (_players.LocalEntity is not { } actor) throw new InvalidOperationException("No actor.");
        if (!_bui.IsUiOpen(handle.Target, AiUi.Key, actor))
        {
            _bui.OpenUi(handle.Target, AiUi.Key, predicted: true);
            return "interface-requested";
        }
        _bui.ClientSendUiMessage(handle.Target, AiUi.Key, new StationAiRadialMessage { Event = option.Event });
        return "dispatched";
    }

    private void ClickControl(BridgeRequest request)
    {
        var control = ResolveControl(request);
        var point = (Vector2) control.GlobalPixelPosition + (Vector2) control.PixelSize / 2;
        StationAiBridgeInput.Move(point);
        var hit = _ui.MouseGetControl(_input.MouseScreenPosition);
        while (hit != null && hit != control) hit = hit.Parent;
        if (hit == null) throw new InvalidOperationException("Control is covered or clipped. Refresh or scroll it into view.");
        PressKey(Keyboard.Key.MouseLeft, true);
        PressKey(Keyboard.Key.MouseLeft, false);
    }

    private void SendUiKey(BridgeRequest request)
    {
        var name = request.Required("key");
        if (!Enum.TryParse<Keyboard.Key>(name, true, out var key) || !Enum.IsDefined(key) ||
            name is not ("Enter" or "Escape" or "Tab" or "BackSpace" or "Delete" or "Left" or "Right" or "Up" or "Down" or "Home" or "End" or "PageUp" or "PageDown" or "MouseLeft" or "MouseRight" or "MouseMiddle"))
            throw new ArgumentException("Use UI navigation keys or mouse buttons; game actions use input.");
        if (key is Keyboard.Key.MouseLeft or Keyboard.Key.MouseRight or Keyboard.Key.MouseMiddle) CheckPointerTarget();
        if (_ui.KeyboardFocused is { } focused && Excluded(focused)) throw new InvalidOperationException("This UI is outside gameplay.");
        _inputLease.Begin("key/" + name, request.Int("holdMs"), Now, () => PressKey(key, true), () => PressKey(key, false));
    }

    private void MovePointer(BridgeRequest request)
    {
        var point = Point(request);
        if (point.X < 0 || point.Y < 0 || point.X >= _ui.RootControl.PixelWidth || point.Y >= _ui.RootControl.PixelHeight)
            throw new ArgumentException("Pointer is outside the game window.");
        StationAiBridgeInput.Move(point);
        CheckPointerTarget();
    }

    private void CheckPointerTarget()
    {
        var hit = _ui.MouseGetControl(_input.MouseScreenPosition);
        if (hit != null && Excluded(hit)) throw new InvalidOperationException("This UI is outside gameplay.");
    }

    private void PressKey(Keyboard.Key key, bool down)
    {
        var args = new KeyEventArgs(key, false, false, false, false, false, 0);
        if (down) _input.KeyDown(args); else _input.KeyUp(args);
    }

    private void ReleaseExpiredInput() => _inputLease.Tick(Now);

    private void ReleaseInput()
    {
        _inputLease.ReleaseAll();
        _input.ReleaseAllKeys();
        _handles.Begin(Now);
    }

    private void OnFirstKey(KeyEventArgs args, KeyEventType type)
    {
        if (type == KeyEventType.Down && args.Key == Keyboard.Key.F12 && args.Control && args.Shift)
        {
            _session.Pause("Human emergency key Ctrl+Shift+F12");
            Emit("control", Status());
        }
    }

    private static Vector2 Point(BridgeRequest request)
    {
        var point = new Vector2(request.Number("x"), request.Number("y"));
        if (!float.IsFinite(point.X) || !float.IsFinite(point.Y)) throw new ArgumentException("Coordinates must be finite.");
        return point;
    }
}
