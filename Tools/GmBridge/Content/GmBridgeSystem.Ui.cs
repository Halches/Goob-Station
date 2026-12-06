using System.Linq;
using System.Numerics;
using System.Threading;
using System.Threading.Tasks;
using Robust.Client.GameObjects;
using Robust.Client.Graphics.Clyde;
using Robust.Client.Input;
using Robust.Client.UserInterface;
using Robust.Client.UserInterface.Controls;
using Robust.Shared.Input;
using Robust.Shared.Map;
using Robust.Shared.Prototypes;
using Robust.Shared.Timing;
using Robust.Shared.Upload;
using Robust.Shared.Utility;

namespace Content.GmBridge;

public sealed partial class GmBridgeSystem
{
    [Dependency] private readonly IUserInterfaceManager _ui = default!;
    [Dependency] private readonly IInputManager _input = default!;
    [Dependency] private readonly InputSystem _gameInput = default!;
    [Dependency] private readonly IGameTiming _timing = default!;
    [Dependency] private readonly IGamePrototypeLoadManager _upload = default!;
    private readonly GmHandles _uiHandles = new();
    private string _uiSnapshot = "";
    private readonly Dictionary<Keyboard.Key, double> _heldKeys = new();
    private readonly Dictionary<string, (double Deadline, Action Release)> _heldFunctions = new();

    private static string? TextOf(Control control) => control switch
    {
        Button b => b.Text, Label l => l.Text, RichTextLabel r => r.Text,
        LineEdit e => e.Text, TextEdit e => Rope.Collapse(e.TextRope), _ => null,
    };

    private static string Fingerprint(Control control) => $"{control.GetType().Name}/{control.Name}/{TextOf(control)}/{control.ToolTip}/{control is BaseButton { Disabled: true }}";

    private static IEnumerable<Control> Walk(Control root)
    {
        if (!root.VisibleInTree) yield break;
        yield return root;
        foreach (var child in root.Children)
            foreach (var control in Walk(child)) yield return control;
    }

    private object ReadUi(GmRequest request)
    {
        _uiSnapshot = _uiHandles.Begin(GmHost.Now);
        var filter = request.String("uiFilter") ?? request.String("filter") ?? "";
        var controls = _ui.AllRoots.SelectMany(Walk).Distinct()
            .Where(c => c.PixelWidth > 0 && c.PixelHeight > 0)
            .Where(c => filter.Length == 0 || c.GetType().Name.Contains(filter, StringComparison.OrdinalIgnoreCase) ||
                c.Name?.Contains(filter, StringComparison.OrdinalIgnoreCase) == true || TextOf(c)?.Contains(filter, StringComparison.OrdinalIgnoreCase) == true ||
                c.ToolTip?.Contains(filter, StringComparison.OrdinalIgnoreCase) == true)
            .Skip(Math.Max(0, request.Int("offset"))).Take(Math.Clamp(request.Int("limit", 1500), 1, 8000))
            .Select(c => new { id = _uiHandles.Add(c, Fingerprint(c)), type = c.GetType().Name, name = c.Name,
                text = TextOf(c), tooltip = c.ToolTip, x = c.GlobalPixelPosition.X, y = c.GlobalPixelPosition.Y,
                width = c.PixelWidth, height = c.PixelHeight, window = c.Root?.Window is { } window ? (int)window.Id : 1,
                disabled = c is BaseButton { Disabled: true }, focused = c == _ui.KeyboardFocused }).ToArray();
        return new { snapshot = _uiSnapshot, lifetimeSeconds = 30, roots = _ui.AllRoots.Count(), controls };
    }

    private Control ResolveControl(GmRequest request) => (Control)_uiHandles.Resolve(request.Required("snapshot"), request.Required("id"), GmHost.Now,
        target => target is Control c ? Fingerprint(c) : "",
        target => target is Control c && c.VisibleInTree && c.PixelWidth > 0 && c.PixelHeight > 0 && c is not BaseButton { Disabled: true });

    private async Task<object?> UiAction(GmRequest request, CancellationToken cancellation)
    {
        var control = ResolveControl(request);
        switch (request.Required("action"))
        {
            case "focus":
                request.Effect.Mark();
                control.GrabKeyboardFocus();
                var focused = _ui.KeyboardFocused == control;
                return new GmOutcome(focused ? "verified" : "failed", new { focused }, "Native keyboard focus state after request.");
            case "setText":
                if (control is not LineEdit { Editable: true } edit) throw new ArgumentException("Focus this control and use input/text for a non-LineEdit editor.");
                var expected = request.String("text") ?? "";
                request.Effect.Mark();
                edit.SetText(expected, invokeEvent: true);
                return new GmOutcome(edit.Text == expected ? "verified" : "failed", new { text = edit.Text, expected }, "Native field contents after SetText and change event.");
            case "click": case "rightClick": case "doubleClick":
                var point = (Vector2)control.GlobalPixelPosition + (Vector2)control.PixelSize / 2;
                GmNative.Move(point, control.Root?.Window is { } clickWindow ? (int)clickWindow.Id : 1);
                var hit = _ui.MouseGetControl(_input.MouseScreenPosition);
                while (hit != null && hit != control) hit = hit.Parent;
                if (hit == null) throw new InvalidOperationException("Control is covered or clipped; scroll or refresh the UI.");
                var button = request.Required("action") == "rightClick" ? Keyboard.Key.MouseRight : Keyboard.Key.MouseLeft;
                request.Effect.Mark();
                Tap(button);
                if (request.Required("action") == "doubleClick")
                {
                    await Task.Delay(80, cancellation);
                    control = ResolveControl(request);
                    var secondHit = _ui.MouseGetControl(_input.MouseScreenPosition);
                    while (secondHit != null && secondHit != control) secondHit = secondHit.Parent;
                    if (secondHit == null) throw new InvalidOperationException("Double-click target changed after the first click. Observe before retrying.");
                    Tap(button);
                }
                return new { dispatched = true, x = point.X, y = point.Y };
            case "scroll":
                request.Effect.Mark();
                GmNative.Move((Vector2)control.GlobalPixelPosition + (Vector2)control.PixelSize / 2, control.Root?.Window is { } scrollWindow ? (int)scrollWindow.Id : 1);
                GmNative.Scroll(new Vector2(request.Number("x"), request.Number("y")));
                return new { dispatched = true };
            case "drag":
                request.Effect.Mark();
                GmNative.Move((Vector2)control.GlobalPixelPosition + (Vector2)control.PixelSize / 2, control.Root?.Window is { } dragWindow ? (int)dragWindow.Id : 1);
                Press(Keyboard.Key.MouseLeft, true);
                try
                {
                    await Task.Delay(50, cancellation);
                    GmNative.Move(Point(request), control.Root?.Window is { } destinationWindow ? (int)destinationWindow.Id : 1);
                    await Task.Delay(50, cancellation);
                }
                finally { Press(Keyboard.Key.MouseLeft, false); }
                return new { dispatched = true };
            default: throw new ArgumentException("Use click, rightClick, doubleClick, focus, setText, scroll or drag; native input supports custom widgets.");
        }
    }

    private object Bindings() => _input.AllBindings.Select(b => new { function = b.Function.FunctionName, key = b.BaseKey.ToString(), binding = b.GetKeyString() }).ToArray();

    private object Input(GmRequest request)
    {
        switch (request.Required("kind"))
        {
            case "pointer": GmNative.Move(Point(request), request.Int("window", 1)); break;
            case "scroll": GmNative.Scroll(new Vector2(request.Number("x"), request.Number("y"))); break;
            case "text": GmNative.Text(request.Required("text")); break;
            case "key":
                if (!Enum.TryParse<Keyboard.Key>(request.Required("key"), true, out var key) || !Enum.IsDefined(key) || key == Keyboard.Key.Unknown)
                    throw new ArgumentException("Unknown native key.");
                var action = request.String("action") ?? "tap";
                if (action == "up") { Press(key, false); _heldKeys.Remove(key); }
                else if (action == "tap") Tap(key);
                else if (action == "down") { Press(key, true); _heldKeys[key] = GmHost.Now + Math.Clamp(request.Int("holdMs", 1000), 1, 5000) / 1000d; }
                else throw new ArgumentException("Use tap, down or up.");
                break;
            case "function": SendGameInput(request); break;
            default: throw new ArgumentException("Use pointer, scroll, text, key or function.");
        }
        return new { dispatched = true, kind = request.Required("kind") };
    }

    private void SendGameInput(GmRequest request)
    {
        if (_players.LocalSession is not { AttachedEntity: { } actor } session) throw new InvalidOperationException("No attached entity.");
        var name = request.Required("function");
        if (!_input.NetworkBindMap.FunctionExists(name)) throw new ArgumentException("Unknown native bound function. Read bindings.");
        var function = new BoundKeyFunction(name);
        var target = request.String("entity") is { } id ? Resolve(id) : EntityUid.Invalid;
        var coords = target.IsValid() ? Transform(target).Coordinates : request.Has("x") || request.Has("y")
            ? new EntityCoordinates(Transform(actor).ParentUid, Point(request)) : Transform(actor).Coordinates;
        void Send(BoundKeyState state)
        {
            if (_players.LocalSession != session || _players.LocalEntity != actor) return;
            _gameInput.HandleInputCommand(session, function, new ClientFullInputCmdMessage(_timing.CurTick, _timing.TickFraction,
                _input.NetworkBindMap.KeyFunctionID(function), coords, _input.MouseScreenPosition, state, target));
        }
        var action = request.String("action") ?? "tap";
        if (action == "up") { Send(BoundKeyState.Up); _heldFunctions.Remove(name); return; }
        if (action is not ("tap" or "down")) throw new ArgumentException("Use tap, down or up.");
        if (_heldFunctions.Remove(name, out var previous)) previous.Release();
        Send(BoundKeyState.Down);
        if (action == "tap") Send(BoundKeyState.Up);
        else _heldFunctions[name] = (GmHost.Now + Math.Clamp(request.Int("holdMs", 1000), 1, 5000) / 1000d, () => Send(BoundKeyState.Up));
    }

    private void Press(Keyboard.Key key, bool down)
    {
        var args = new KeyEventArgs(key, false, _input.IsKeyDown(Keyboard.Key.Alt), _input.IsKeyDown(Keyboard.Key.Control),
            _input.IsKeyDown(Keyboard.Key.Shift), _input.IsKeyDown(Keyboard.Key.LSystem) || _input.IsKeyDown(Keyboard.Key.RSystem), 0);
        if (down) _input.KeyDown(args); else _input.KeyUp(args);
    }

    private void Tap(Keyboard.Key key) { Press(key, true); Press(key, false); }
    private static Vector2 Point(GmRequest request)
    {
        var point = new Vector2(request.Number("x"), request.Number("y"));
        if (!float.IsFinite(point.X) || !float.IsFinite(point.Y)) throw new ArgumentException("Coordinates must be finite.");
        return point;
    }

    private void ReleaseExpiredInput()
    {
        foreach (var (key, deadline) in _heldKeys.ToArray())
            if (GmHost.Now >= deadline) { Press(key, false); _heldKeys.Remove(key); }
        foreach (var (name, held) in _heldFunctions.ToArray())
            if (GmHost.Now >= held.Deadline) { held.Release(); _heldFunctions.Remove(name); }
    }

    private void ReleaseInput()
    {
        foreach (var key in _heldKeys.Keys.ToArray()) Press(key, false);
        foreach (var held in _heldFunctions.Values.ToArray()) held.Release();
        _heldKeys.Clear(); _heldFunctions.Clear();
    }

    private void OnFirstKey(KeyEventArgs args, KeyEventType type)
    {
        if (type != KeyEventType.Down || args.Key != Keyboard.Key.F11 || !args.Control || !args.Shift) return;
        _session.Pause();
        GmNative.Files.CancelAll();
        Emit("control", new { reason = "Local Ctrl+Shift+F11 pause", status = Status() });
    }
}
