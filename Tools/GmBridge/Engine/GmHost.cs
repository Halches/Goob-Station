using System;
using System.Diagnostics;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using Robust.Shared.Asynchronous;
using Robust.Client;
using Robust.Client.Console;
using Robust.Shared.Console;
using Robust.Shared.IoC;
using Robust.Shared.Utility;

namespace Content.GmBridge;

public sealed class GmHost : IDisposable
{
    private readonly ITaskManager _tasks;
    private Func<GmRequest, object?>? _execute;
    private Action? _releaseInput;
    private object? _owner;
    private readonly GmPipe _pipe;
    private static GmHost? _instance;
    public GmSession Session { get; }
    public GmJournal Journal { get; } = new();
    public int Generation { get; private set; }
    public static bool Enabled => Environment.GetEnvironmentVariable("SS14_GM_BRIDGE") == "1";
    public static int ProcessId => Environment.ProcessId;
    public static double Now => (double)Stopwatch.GetTimestamp() / Stopwatch.Frequency;
    public string? Failure => _pipe.Failure;

    public static GmHost GetOrCreate(ITaskManager tasks) => _instance ??= new GmHost(tasks);

    private GmHost(ITaskManager tasks)
    {
        _tasks = tasks;
        Session = new GmSession(() => _releaseInput?.Invoke());
        Session.Completed += operation => _tasks.RunOnMainThread(() => GmNative.Append(Journal.Add("operation", operation)));
        _pipe = new GmPipe($"SS14.Gm.{ProcessId}", ExecuteAsync);
    }

    public void Attach(object owner, Func<GmRequest, object?> execute, Action releaseInput)
    {
        _owner = owner;
        _execute = execute;
        _releaseInput = releaseInput;
        Generation++;
    }

    public void Detach(object owner)
    {
        if (!ReferenceEquals(_owner, owner)) return;
        Session.SetContext($"disconnected/{++Generation}", false);
        _execute = null;
        _releaseInput = null;
        _owner = null;
        GmNative.Files.CancelAll();
        GmNative.Append(Journal.Add("context", DisconnectedStatus()));
    }

    private object DisconnectedStatus() => new
    {
        apiVersion = 1, protocol = 1, mode = "gm-client", processId = ProcessId, controlSessionGuard = true,
        connected = false, server = (string?)null, connection = Generation, actor = (string?)null,
        session = Session.Token, paused = Session.Paused, permitted = false, admin = (object?)null,
        cursor = Journal.Cursor, dataDirectory = GmNative.DataDirectory, failure = Failure,
        launchAccount = GmConnectCommand.Account, launchFailure = GmConnectCommand.Failure, storageFailure = GmNative.StorageFailure,
    };

    private object? Dispatch(GmRequest request)
    {
        if (request.Required("op") == "connection")
        {
            var id = request.Required("operationId");
            _ = Session.ExecuteAsync(request.Required("session"), id, request.Fingerprint, ct => OnGameThread(() =>
            {
                ct.ThrowIfCancellationRequested();
                var console = IoCManager.Resolve<IClientConsoleHost>();
                switch (request.Required("action"))
                {
                    case "disconnect": request.Effect.Mark(); IoCManager.Resolve<IBaseClient>().DisconnectFromServer("GM client requested disconnect"); break;
                    case "connect":
                        var account = request.Required("account");
                        var server = request.Required("server");
                        request.Effect.Mark();
                        console.ExecuteCommand("gmconnect " + CommandParsing.Escape(account) + " " + CommandParsing.Escape(server) + " " + CommandParsing.Escape(request.String("publicKey") ?? "-"));
                        break;
                    default: throw new ArgumentException("Use connect or disconnect.");
                }
                return (object?)new { dispatched = true, verify = "Read status after the native connection transition." };
            }, ct), () => request.Effect.Started, controlRequest: true);
            return Session.Get(id);
        }
        if (_execute != null) return _execute(request);
        return request.Required("op") switch
        {
            "status" => DisconnectedStatus(),
            "operation" => Session.Get(request.Required("operationId")),
            "operations" => Session.Recent(request.Int("limit", 40)),
            "wait" => Journal.Read(request.Long("after")),
            "control" => DisconnectedControl(request),
            _ => throw new InvalidOperationException("Client is disconnected. Read status or use connection/connect."),
        };
    }

    private object DisconnectedControl(GmRequest request)
    {
        switch (request.Required("action"))
        {
            case "pause": case "stop": Session.Pause(request.String("session")); break;
            case "resume": Session.Resume(request.String("session")); break;
            case "cancel": Session.Cancel(request.Required("operationId"), request.String("session")); break;
            default: throw new ArgumentException("Use pause, stop, resume or cancel.");
        }
        return DisconnectedStatus();
    }

    public Task<object?> OnGameThread(Func<object?> action, CancellationToken cancellation = default)
    {
        var completion = new TaskCompletionSource<object?>(TaskCreationOptions.RunContinuationsAsynchronously);
        _tasks.RunOnMainThread(() =>
        {
            if (cancellation.IsCancellationRequested) { completion.TrySetCanceled(cancellation); return; }
            try { completion.TrySetResult(action()); }
            catch (Exception e) { completion.TrySetException(e); }
        });
        return completion.Task.WaitAsync(cancellation);
    }

    public async Task<object?> OnGameThreadAsync(Func<Task<object?>> action, CancellationToken cancellation)
    {
        var result = await OnGameThread(() => action(), cancellation);
        return await ((Task<object?>)result!).WaitAsync(cancellation);
    }

    private async Task<object?> ExecuteAsync(JsonElement body, CancellationToken cancellation)
    {
        var request = new GmRequest(body);
        var deadline = Now + Math.Clamp(request.Int("timeoutMs", 20000), 0, 20000) / 1000d;
        while (true)
        {
            var result = await OnGameThread(() => Dispatch(request), cancellation);
            if (result is Task<object?> task) return await task.WaitAsync(cancellation);
            if (request.Required("op") != "wait" || result is not GmDelta delta || delta.ResyncRequired ||
                delta.Cursor > request.Long("after") || Now >= deadline) return result;
            await Task.Delay(100, cancellation);
        }
    }

    public void Dispose() => _pipe.Dispose();
}
