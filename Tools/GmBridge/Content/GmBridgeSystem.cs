using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Content.Client.Administration.Managers;
using Content.Client.Administration.Systems;
using Content.Client.GameTicking.Managers;
using Robust.Client.Console;
using Robust.Client.Player;
using Robust.Client.State;
using Robust.Shared.Asynchronous;
using Robust.Shared.Console;
using Robust.Shared.Containers;
using Robust.Shared.Network;
using Robust.Shared.Prototypes;
using Robust.Shared.Upload;
using Robust.Shared.Utility;

namespace Content.GmBridge;

public sealed partial class GmBridgeSystem : EntitySystem
{
    [Dependency] private readonly ITaskManager _tasks = default!;
    [Dependency] private readonly IClientNetManager _net = default!;
    [Dependency] private readonly IPlayerManager _players = default!;
    [Dependency] private readonly IStateManager _states = default!;
    [Dependency] private readonly IClientConsoleHost _console = default!;
    [Dependency] private readonly IClientAdminManager _admin = default!;
    [Dependency] private readonly ClientGameTicker _ticker = default!;
    [Dependency] private readonly IViewVariablesManager _variables = default!;
    [Dependency] private readonly IPrototypeManager _prototypes = default!;
    private GmHost? _host;
    private GmSession _session = default!;
    private GmJournal _journal = default!;
    private readonly GmVv _vv = new();
    private INetChannel? _channel;
    private int _connection;
    private int _rightsRevision;
    private string? _dispatchId;
    private string _rightsFingerprint = "";
    private double _lastObservation;
    private int _lastUiFingerprint;
    private string _lastFiles = "";
    private string _lastActor = "";
    private long _uiRevision;

    public override void Initialize()
    {
        base.Initialize();
        if (!GmHost.Enabled) return;
        _host = GmHost.GetOrCreate(_tasks);
        _session = _host.Session;
        _journal = _host.Journal;
        _session.Invalidated += InvalidateHandles;
        _host.Attach(this, Execute, ReleaseInput);
        _console.AddString += OnConsole;
        _admin.AdminStatusUpdated += OnAdminStatus;
        _input.FirstChanceOnKeyEvent += OnFirstKey;
        SynchronizeContext();
    }

    private void OnAdminStatus()
    {
        var data = _admin.GetAdminData(true);
        var fingerprint = data == null ? "" : $"{data.Active}/{data.Flags}";
        if (_rightsFingerprint == fingerprint) return;
        _rightsFingerprint = fingerprint;
        _rightsRevision++;
        SynchronizeContext();
    }

    private void InvalidateHandles()
    {
        _vv.Clear();
        _uiSnapshot = "";
        _uiHandles.Clear();
        GmNative.Files.CancelAll();
    }
    private void OnConsole(object? sender, AddStringArgs message) => Emit("console", new
    {
        text = message.Text.ToString(), local = message.Local, reportedError = message.Error,
        operationId = message.Local ? _dispatchId : null,
        correlation = message.Local ? "local-dispatch" : "uncorrelated-native-server-output",
    });
    public override void Update(float frameTime)
    {
        if (_host == null) return;
        SynchronizeContext();
        ReleaseExpiredInput();
        if (GmHost.Now - _lastObservation >= 0.25)
        {
            _lastObservation = GmHost.Now;
            var uiFingerprint = new HashCode();
            foreach (var control in _ui.AllRoots.SelectMany(Walk).Take(8000))
            {
                uiFingerprint.Add(Fingerprint(control));
                uiFingerprint.Add(control.GlobalPixelPosition);
                uiFingerprint.Add(control.PixelSize);
                uiFingerprint.Add(control == _ui.KeyboardFocused);
            }
            var current = uiFingerprint.ToHashCode();
            if (current != _lastUiFingerprint) { _lastUiFingerprint = current; Emit("ui.changed", new { revision = ++_uiRevision }); }
            var files = GmNative.Files.Pending();
            var fileIds = string.Join("/", files.Select(f => f.Id));
            if (fileIds != _lastFiles) { _lastFiles = fileIds; Emit("files", files); }
            var actor = _players.LocalEntity is { } uid && !Deleted(uid) ? $"{GetNetEntity(uid)}/{Transform(uid).Coordinates}" : "";
            if (actor != _lastActor) { _lastActor = actor; Emit("actor.changed", new { actor }); }
        }
    }

    private void SynchronizeContext()
    {
        if (!ReferenceEquals(_channel, _net.ServerChannel)) { _channel = _net.ServerChannel; _connection++; }
        var identity = $"{_host!.Generation}/{_connection}/{_ticker.RoundStartTimeSpan}/{_ticker.IsGameStarted}/{_rightsRevision}";
        if (!_session.SetContext(identity, _channel != null && _admin.GetAdminData(true) != null)) return;
        _journal.Clear();
        Emit("context", Status());
    }

    private void Emit(string kind, object? data)
    {
        var entry = _journal.Add(kind, data);
        GmNative.Append(entry);
    }

    private object Status() => new
    {
        apiVersion = 1, protocol = 1, mode = "gm-client", processId = GmHost.ProcessId, controlSessionGuard = true,
        connected = _channel != null, server = _channel?.RemoteEndPoint.ToString(),
        connection = _host!.Generation, round = _ticker.RoundStartTimeSpan.ToString(),
        state = _states.CurrentState?.GetType().Name,
        actor = _players.LocalEntity is { } entity ? GetNetEntity(entity).ToString() : null,
        session = _session.Token, paused = _session.Paused, permitted = _session.Permitted,
        admin = _admin.GetAdminData(true) is { } data ? new { data.Active, flags = data.Flags.ToString() } : null,
        cursor = _journal.Cursor, dataDirectory = GmNative.DataDirectory, failure = _host?.Failure,
        launchAccount = GmConnectCommand.Account, launchFailure = GmConnectCommand.Failure, storageFailure = GmNative.StorageFailure,
    };

    private object Capabilities() => new
    {
        apiVersion = 1, serverAutomation = false, commandPolicy = "native-server-permissions",
        operations = new[] { "status", "capabilities", "commands", "completions", "console", "players", "entities", "entity", "prototypes",
            "vv.open", "vv.data", "vv.close", "vv.read", "vv.readMany", "vv.list", "vv.write", "vv.writeMany", "vv.invoke", "vv.modify", "map.read", "placement",
            "ui", "ui.act", "bindings", "input", "files", "files.reply", "prototype.load", "resources.upload",
            "observe", "wait", "operations", "operation", "control", "connection", "screenshot" },
        note = "Commands and GM UI are discovered at runtime. A console reply is not a server completion receipt.",
        mapSaveDestination = "savemap/savegrid use server user-data paths; local export requires a native export facility.",
    };

    private object? Execute(GmRequest request)
    {
        SynchronizeContext();
        return request.Required("op") switch
        {
            "status" => Status(), "capabilities" => Capabilities(),
            "commands" => Commands(request), "completions" => Completions(request),
            "players" => Players(request), "entities" => Entities(request), "entity" => Entity(request), "prototypes" => Prototypes(request),
            "ui" => ReadUi(request), "bindings" => Bindings(),
            "vv.open" => OpenVv(request), "vv.data" => VvData(request), "vv.close" => CloseVv(request),
            "vv.read" => VvRead(request), "vv.readMany" => VvReadMany(request), "vv.list" => VvList(request), "map.read" => ReadMap(request),
            "files" => GmNative.Files.Pending(),
            "operations" => _session.Recent(request.Int("limit", 40)), "operation" => _session.Get(request.Required("operationId")),
            "control" => Control(request), "screenshot" => GmNative.Screenshot(),
            "observe" => new { status = Status(), delta = _journal.Read(request.Long("after")), players = Players(request),
                files = GmNative.Files.Pending(), ui = request.Bool("ui", true) ? ReadUi(request) : null },
            "wait" => _journal.Read(request.Long("after")),
            "console" or "vv.write" or "vv.writeMany" or "vv.invoke" or "vv.modify" or "placement" or "ui.act" or "input" or "files.reply" or "prototype.load" or "resources.upload" => Submit(request),
            _ => throw new ArgumentException("Unknown operation. Read capabilities."),
        };
    }

    private object Submit(GmRequest request)
    {
        var id = request.Required("operationId");
        _ = _session.ExecuteAsync(request.Required("session"), id, request.Fingerprint, ct =>
            _host!.OnGameThreadAsync(async () =>
            {
                ct.ThrowIfCancellationRequested();
                _dispatchId = id;
                try
                {
                    Emit("dispatch", new { operationId = id, op = request.Required("op") });
                    return await Mutate(request, ct);
                }
                finally { _dispatchId = null; }
            }, ct), () => request.Effect.Started, allowUnprivileged: IsNativeAllowedCommand(request));
        return _session.Get(id);
    }

    private async Task<object?> Mutate(GmRequest request, CancellationToken cancellation)
    {
        switch (request.Required("op"))
        {
            case "console": return RunConsole(request);
            case "placement": return await Place(request, cancellation);
            case "vv.writeMany": return await VvWriteMany(request, cancellation);
            case "ui.act": return await UiAction(request, cancellation);
            case "input": request.Effect.Mark(); return Input(request);
            case "files.reply": request.Effect.Mark(); GmNative.Files.Respond(request.Required("id"), request.String("path")); return new GmOutcome("verified", GmNative.Files.Pending(), "Selected local dialog was resolved.");
            case "prototype.load": return await LoadPrototype(request, cancellation);
            case "resources.upload": RequireCommand("uploadfolder"); request.Effect.Mark(); return UploadResources(request);
            case "vv.modify": RequireCommand("vv"); return _vv.Modify(request);
            case "vv.write":
                RequireCommand("vvwrite");
                request.Effect.Mark();
                if (request.String("side") == "client") _variables.WritePath(request.Required("path"), request.Required("value"));
                else await _variables.WriteRemotePath(request.Required("path"), request.Required("value")).WaitAsync(TimeSpan.FromSeconds(20), cancellation);
                return new { acknowledged = true, side = request.String("side") ?? "server", verify = "Read the resulting property/state." };
            case "vv.invoke":
                RequireCommand("vvinvoke");
                request.Effect.Mark();
                return request.String("side") == "client" ? _variables.InvokePath(request.Required("path"), request.String("arguments") ?? "")?.ToString()
                    : await _variables.InvokeRemotePath(request.Required("path"), request.String("arguments") ?? "").WaitAsync(TimeSpan.FromSeconds(20), cancellation);
            default: throw new ArgumentException("Unknown mutation.");
        }
    }

    private object Control(GmRequest request)
    {
        switch (request.Required("action"))
        {
            case "pause": case "stop": _session.Pause(request.String("session")); GmNative.Files.CancelAll(); break;
            case "resume": _session.Resume(request.String("session")); break;
            case "cancel": _session.Cancel(request.Required("operationId"), request.String("session")); ReleaseInput(); break;
            default: throw new ArgumentException("Use pause, stop, resume or cancel.");
        }
        Emit("control", Status());
        return Status();
    }

    private bool IsNativeAllowedCommand(GmRequest request)
    {
        if (request.String("op") != "console" || request.Bool("remote")) return false;
        var arguments = new List<string>();
        CommandParsing.ParseArguments(request.Required("command"), arguments);
        return arguments.Count != 0 && _admin.CanCommand(arguments[0]);
    }

    private void RequireCommand(string name)
    {
        if (!_admin.CanCommand(name)) GmNative.Deny($"The current account cannot execute {name}.");
    }

    private object Commands(GmRequest request)
    {
        var filter = request.String("filter") ?? "";
        return _console.AvailableCommands.Values.Where(c => c.Command.Contains(filter, StringComparison.OrdinalIgnoreCase) ||
                c.Description.Contains(filter, StringComparison.OrdinalIgnoreCase))
            .OrderBy(c => c.Command).Skip(Math.Max(0, request.Int("offset"))).Take(Math.Clamp(request.Int("limit", 300), 1, 3000))
            .Select(c => new { name = c.Command, description = c.Description, help = c.Help,
                allowed = _admin.CanCommand(c.Command), server = c.GetType().Name == "ServerDummyCommand" }).ToArray();
    }

    private async Task<object?> Completions(GmRequest request)
    {
        var text = request.Required("command");
        var arguments = new List<string>();
        CommandParsing.ParseArguments(text, arguments);
        if (text.EndsWith(' ')) arguments.Add("");
        using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(20));
        return await _console.GetCompletions(arguments, text, timeout.Token);
    }

    private object RunConsole(GmRequest request)
    {
        var command = request.Required("command");
        var cursor = _journal.Cursor;
        var remote = request.Bool("remote") || command.TrimStart().StartsWith('>');
        if (remote)
        {
            if (command.TrimStart().StartsWith('>')) command = command.TrimStart()[1..].TrimStart();
            request.Effect.Mark();
            _console.RemoteExecuteCommand(null, command);
        }
        else
        {
            var arguments = new List<string>();
            CommandParsing.ParseArguments(command, arguments);
            if (arguments.Count == 0) throw new ArgumentException("Empty command.");
            RequireCommand(arguments[0]);
            request.Effect.Mark();
            _console.ExecuteCommand(command);
        }
        return new { dispatched = true, command, remote, after = cursor, verify = "Observe events and read game state; remote output has no operation IDs." };
    }

    private async Task<object?> OpenVv(GmRequest request) { RequireCommand("vv"); return await _vv.Open(request); }
    private async Task<object?> VvData(GmRequest request) { RequireCommand("vv"); return await _vv.Data(request); }
    private object CloseVv(GmRequest request) { _vv.Close(request.Required("handle")); return new { closed = true }; }
    private async Task<object?> VvRead(GmRequest request)
    {
        RequireCommand("vvread");
        return request.String("side") == "client" ? _variables.ReadPathSerialized(request.Required("path")) :
            await _variables.ReadRemotePath(request.Required("path")).WaitAsync(TimeSpan.FromSeconds(20));
    }
    private async Task<object?> VvList(GmRequest request)
    {
        RequireCommand("vv");
        var options = new VVListPathOptions();
        var values = request.String("side") == "client" ? _variables.ListPath(request.Required("path"), options) :
            await _variables.ListRemotePath(request.Required("path"), options).WaitAsync(TimeSpan.FromSeconds(20));
        return values.Take(Math.Clamp(request.Int("limit", 200), 1, 500)).ToArray();
    }

    public override void Shutdown()
    {
        if (_host != null)
        {
            _admin.AdminStatusUpdated -= OnAdminStatus;
            _console.AddString -= OnConsole;
            _input.FirstChanceOnKeyEvent -= OnFirstKey;
            _host.Detach(this);
            _session.Invalidated -= InvalidateHandles;
        }
        base.Shutdown();
    }
}
