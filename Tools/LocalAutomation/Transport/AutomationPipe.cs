using System;
using System.IO;
using System.IO.Pipes;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using Robust.Shared.Asynchronous;
using Robust.Shared.Log;

namespace Robust.Shared.LocalAutomation;

public sealed class AutomationPipe : IDisposable
{
    private static readonly JsonSerializerOptions JsonOptions = new(JsonSerializerDefaults.Web);
    private readonly CancellationTokenSource _shutdown = new();
    private readonly ITaskManager _tasks;
    private readonly ISawmill _log;
    private readonly Func<AutomationRequest, object?> _execute;

    public static int ConfiguredPort =>
        int.TryParse(Environment.GetEnvironmentVariable("SS14_AUTOMATION_PORT"), out var port) &&
        port is >= 1024 and <= 65535 ? port : 0;

    public static string ClientInstance
    {
        get
        {
            var instance = Environment.GetEnvironmentVariable("SS14_AUTOMATION_CLIENT_INSTANCE") ?? "";
            if (instance.Length != 0 && !Regex.IsMatch(instance, "\\A[A-Za-z0-9_-]{1,32}\\z"))
                throw new InvalidOperationException("Invalid local automation client instance.");
            return instance;
        }
    }

    public AutomationPipe(int port, bool server, ITaskManager tasks, ILogManager logs, Func<AutomationRequest, object?> execute)
    {
        if (ConfiguredPort != port || port == 0)
            throw new InvalidOperationException("Automation is disabled for this process.");

        _tasks = tasks;
        _log = logs.GetSawmill("automation");
        _execute = execute;
        var name = $"SS14.GoobStation.{port}.{(server ? "server" : "client")}";
        if (!server && ClientInstance.Length != 0)
            name += $".{ClientInstance}";
        var cancellation = _shutdown.Token;
        _ = Task.Run(() => Listen(name, cancellation), cancellation);
    }

    private async Task Listen(string name, CancellationToken shutdown)
    {
        try
        {
            _log.Info($"Listening on {name}.");
            while (!shutdown.IsCancellationRequested)
            {
                using var pipe = new NamedPipeServerStream(name, PipeDirection.InOut, 1,
                    PipeTransmissionMode.Byte, PipeOptions.Asynchronous | PipeOptions.CurrentUserOnly);
                await pipe.WaitForConnectionAsync(shutdown);
                using var timeout = CancellationTokenSource.CreateLinkedTokenSource(shutdown);
                timeout.CancelAfter(TimeSpan.FromSeconds(10));
                try
                {
                    await Exchange(pipe, timeout);
                }
                catch (OperationCanceledException) when (timeout.IsCancellationRequested)
                {
                    // The peer timed out, or the game is shutting down.
                }
                catch (IOException)
                {
                    // The peer disconnected before receiving the result.
                }
            }
        }
        catch (OperationCanceledException) when (shutdown.IsCancellationRequested)
        {
        }
        catch (Exception e)
        {
            _log.Error($"The local automation pipe {name} stopped: {e}");
        }
    }

    private async Task Exchange(Stream pipe, CancellationTokenSource timeout)
    {
        var cancellation = timeout.Token;
        using var reader = new StreamReader(pipe, new UTF8Encoding(false), leaveOpen: true);
        await using var writer = new StreamWriter(pipe, new UTF8Encoding(false), leaveOpen: true);
        object response;
        try
        {
            var line = await reader.ReadLineAsync(cancellation);
            if (line == null)
                return;

            using var json = JsonDocument.Parse(line);
            // Large native map loads/saves may legitimately take more than ten seconds.
            // Keep the initial read bounded and allow a bounded deadline per operation.
            if (json.RootElement.TryGetProperty("timeoutMs", out var deadline) &&
                deadline.ValueKind == JsonValueKind.Number &&
                deadline.TryGetInt32(out var timeoutMs) && timeoutMs is >= 100 and <= 180000)
                timeout.CancelAfter(TimeSpan.FromMilliseconds(timeoutMs));
            var result = new TaskCompletionSource<object>(TaskCreationOptions.RunContinuationsAsynchronously);
            var request = new AutomationRequest(json.RootElement.Clone());
            _tasks.RunOnMainThread(() =>
            {
                if (cancellation.IsCancellationRequested)
                    return;

                try
                {
                    result.SetResult(new { ok = true, result = _execute(request) });
                }
                catch (Exception e)
                {
                    result.SetResult(new { ok = false, error = e.Message });
                }
            });
            response = await result.Task.WaitAsync(cancellation);
        }
        catch (JsonException e)
        {
            response = new { ok = false, error = e.Message };
        }

        await writer.WriteLineAsync(JsonSerializer.Serialize(response, JsonOptions).AsMemory(), cancellation);
        await writer.FlushAsync(cancellation);
        // Wait for the caller to close its connection so the response survives closing the server handle.
        await reader.ReadAsync(new char[1].AsMemory(), cancellation);
    }

    public void Dispose()
    {
        _shutdown.Cancel();
        _shutdown.Dispose();
    }
}

public readonly struct AutomationRequest
{
    private readonly JsonElement _body;

    internal AutomationRequest(JsonElement body) => _body = body;

    public bool Has(string name) => _body.TryGetProperty(name, out _);

    public string? String(string name) => _body.TryGetProperty(name, out var value) ? value.GetString() : null;

    public string RequiredString(string name) => String(name) is { Length: > 0 } value ? value
        : throw new ArgumentException($"'{name}' must be a non-empty string.");

    public float Number(string name, float? fallback = null) => _body.TryGetProperty(name, out var value)
        ? value.GetSingle() : fallback ?? throw new ArgumentException($"Missing '{name}'.");

    public int Integer(string name, int fallback) => _body.TryGetProperty(name, out var value) ? value.GetInt32() : fallback;
}
