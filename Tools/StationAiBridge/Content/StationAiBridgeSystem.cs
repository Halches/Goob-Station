using System;
using Content.Client.GameTicking.Managers;
using Content.Shared.Silicons.StationAi;
using Robust.Client.Input;
using Robust.Client.Player;
using Robust.Client.State;
using Robust.Shared.Asynchronous;
using Robust.Shared.Network;

namespace Content.StationAiBridge;

public sealed partial class StationAiBridgeSystem : EntitySystem
{
    [Dependency] private readonly ITaskManager _tasks = default!;
    [Dependency] private readonly IClientNetManager _net = default!;
    [Dependency] private readonly IPlayerManager _players = default!;
    [Dependency] private readonly IStateManager _states = default!;
    [Dependency] private readonly IInputManager _input = default!;
    [Dependency] private readonly ClientGameTicker _ticker = default!;

    private BridgeHost? _host;
    private BridgeSession _session = default!;
    private readonly BridgeJournal _journal = new();
    private INetChannel? _channel;
    private int _connection;
    private bool Enabled => _host != null;
    private static double Now => BridgeHost.Now;

    public override void Initialize()
    {
        base.Initialize();
        _session = new BridgeSession(ReleaseInput);
        if (!BridgeHost.Enabled)
            return;
        _host = new BridgeHost(_tasks, Execute);
        _storage.BeginRound();
        _input.FirstChanceOnKeyEvent += OnFirstKey;
    }

    public override void Update(float frameTime)
    {
        if (!Enabled) return;
        HookChat();
        SynchronizeContext();
        _session.CheckTimeout(Now);
        ReleaseExpiredInput();
        if (Now - _lastLawPoll > 0.25)
        {
            _lastLawPoll = Now;
            ReadLaws();
        }
    }

    private void SynchronizeContext()
    {
        if (!ReferenceEquals(_channel, _net.ServerChannel))
        {
            _channel = _net.ServerChannel;
            _connection++;
        }
        var actor = _players.LocalEntity;
        var world = $"{_connection}/{_ticker.RoundStartTimeSpan}/{_ticker.IsGameStarted}";
        if (_session.SetContext(world, actor == null ? null : GetNetEntity(actor.Value).ToString(),
                IsEligible(actor)))
        {
            _journal.Clear();
            _rootAi = null;
            _lastLaws = null;
            _lawFingerprint = "";
            _observedEntities.Clear();
            _handles.Begin(Now);
            _storage.BeginRound();
            Emit("context", new { world });
        }
    }

    private object? Execute(BridgeRequest request)
    {
        SynchronizeContext();
        _session.CheckTimeout(Now);
        _session.Touch(Now);
        return request.Required("op") switch
        {
            "status" => Status(),
            "capabilities" => Capabilities(),
            "control" => SetControlMode(request),
            "observe" => Observe(request),
            "wait" => _journal.Read(request.Long("after")),
            "act" => Act(request),
            "screenshot" => _storage.Screenshot(),
            _ => throw new ArgumentException("Unknown bridge operation."),
        };
    }

    private object Status() => new
    {
        apiVersion = 1, processId = BridgeHost.ProcessId,
        state = _states.CurrentState?.GetType().Name,
        connected = _net.ServerChannel != null,
        mode = _players.LocalEntity is { } p && HasComp<StationAiHeldComponent>(p) ? "core" :
            IsEligible(_players.LocalEntity) ? "remote" : "unavailable",
        actor = _session.Actor, session = _session.Token,
        running = _session.Running, reason = _session.Reason,
        cursor = _journal.Cursor, failure = _host?.Failure,
    };

    private object SetControlMode(BridgeRequest request)
    {
        switch (request.Required("action"))
        {
            case "start":
                _session.Start(Now);
                if (_players.LocalEntity is { } p && HasComp<StationAiHeldComponent>(p)) _rootAi = p;
                break;
            case "pause": case "stop": _session.Pause("Human requested pause"); break;
            default: throw new ArgumentException("Use start, pause or stop.");
        }
        Emit("control", Status());
        return Status();
    }

    public override void Shutdown()
    {
        _session.Pause("Client shutting down");
        if (_chat != null) _chat.MessageAdded -= OnChat;
        if (Enabled) _input.FirstChanceOnKeyEvent -= OnFirstKey;
        _host?.Dispose();
        base.Shutdown();
    }
}
