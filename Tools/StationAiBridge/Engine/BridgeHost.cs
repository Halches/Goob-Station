using System;
using System.Diagnostics;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using Robust.Shared.Asynchronous;

namespace Content.StationAiBridge;

public sealed class BridgeHost : IDisposable
{
    private readonly ITaskManager _tasks;
    private readonly Func<BridgeRequest, object?> _execute;
    private readonly BridgePipe _pipe;
    public static bool Enabled => Environment.GetEnvironmentVariable("SS14_STATION_AI") != "0";
    public static int ProcessId => Environment.ProcessId;
    public static double Now => (double) Stopwatch.GetTimestamp() / Stopwatch.Frequency;
    public string? Failure => _pipe.Failure;

    public BridgeHost(ITaskManager tasks, Func<BridgeRequest, object?> execute)
    {
        _tasks = tasks;
        _execute = execute;
        _pipe = new BridgePipe($"SS14.StationAi.{ProcessId}", ExecuteAsync);
    }

    private async Task<object?> ExecuteAsync(JsonElement json, CancellationToken cancellation)
    {
        var request = new BridgeRequest(json);
        var wait = request.Required("op") == "wait";
        var deadline = Now + Math.Clamp(request.Int("timeoutMs", 20000), 0, 20000) / 1000d;
        while (true)
        {
            var result = await OnGameThread(() => _execute(request), cancellation);
            if (result is Task<object?> task)
                return await task.WaitAsync(cancellation);
            if (!wait || result is not BridgeDelta delta || delta.ResyncRequired ||
                delta.Cursor > request.Long("after") || Now >= deadline)
                return result;
            await Task.Delay(100, cancellation);
        }
    }

    private Task<object?> OnGameThread(Func<object?> action, CancellationToken cancellation)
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

    public void Dispose() => _pipe.Dispose();
}
