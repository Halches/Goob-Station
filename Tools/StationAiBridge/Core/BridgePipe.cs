using System;
using System.IO;
using System.IO.Pipes;
using System.Text;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;

namespace Content.StationAiBridge;

/// <summary>Current-user IPC only. The game server never hosts or consumes this protocol.</summary>
public sealed class BridgePipe : IDisposable
{
    public static readonly JsonSerializerOptions JsonOptions = new(JsonSerializerDefaults.Web);
    private readonly CancellationTokenSource _shutdown = new();
    private readonly Func<JsonElement, CancellationToken, Task<object?>> _execute;
    private readonly Task _listener;
    private readonly SemaphoreSlim _connections = new(7);
    public string? Failure { get; private set; }

    public BridgePipe(string name, Func<JsonElement, CancellationToken, Task<object?>> execute)
    {
        _execute = execute;
        _listener = Listen(name, _shutdown.Token);
    }

    private async Task Listen(string name, CancellationToken cancellation)
    {
        try
        {
            while (!cancellation.IsCancellationRequested)
            {
                // Reserve capacity before opening the next instance. Reaching the limit must not kill the listener.
                await _connections.WaitAsync(cancellation);
                NamedPipeServerStream? pipe = null;
                try
                {
                    pipe = new NamedPipeServerStream(name, PipeDirection.InOut, 8, PipeTransmissionMode.Byte,
                        PipeOptions.Asynchronous | PipeOptions.CurrentUserOnly);
                    await pipe.WaitForConnectionAsync(cancellation);
                }
                catch { pipe?.Dispose(); _connections.Release(); throw; }
                _ = ExchangeAndRelease(pipe, cancellation);
            }
        }
        catch (OperationCanceledException) when (cancellation.IsCancellationRequested) { }
        catch (Exception e) { Failure = e.Message; }
    }

    private async Task ExchangeAndRelease(NamedPipeServerStream pipe, CancellationToken cancellation)
    {
        try { await Exchange(pipe, cancellation); }
        finally { _connections.Release(); }
    }

    private async Task Exchange(NamedPipeServerStream pipe, CancellationToken shutdown)
    {
        await using (pipe)
        using (var timeout = CancellationTokenSource.CreateLinkedTokenSource(shutdown))
        {
            timeout.CancelAfter(TimeSpan.FromSeconds(30));
            var cancellation = timeout.Token;
            try
            {
                using var reader = new StreamReader(pipe, new UTF8Encoding(false), leaveOpen: true);
                await using var writer = new StreamWriter(pipe, new UTF8Encoding(false), leaveOpen: true);
                object reply;
                try
                {
                    var body = new StringBuilder();
                    var character = new char[1];
                    while (await reader.ReadAsync(character.AsMemory(), cancellation) != 0)
                    {
                        if (character[0] == '\n') break;
                        if (body.Length >= 65536) throw new ArgumentException("Request exceeds 64 KiB.");
                        body.Append(character[0]);
                    }
                    using var request = JsonDocument.Parse(body.ToString());
                    var result = await _execute(request.RootElement.Clone(), cancellation);
                    reply = new { ok = true, result };
                }
                catch (Exception e) when (e is not OperationCanceledException)
                {
                    reply = new { ok = false, error = e.Message };
                }
                await writer.WriteLineAsync(JsonSerializer.Serialize(reply, JsonOptions).AsMemory(), cancellation);
                await writer.FlushAsync(cancellation);
                // Acknowledge EOF from the caller before disposing a Windows pipe with unread output.
                await reader.ReadAsync(new char[1].AsMemory(), cancellation);
            }
            catch (OperationCanceledException) when (timeout.IsCancellationRequested) { }
            catch (IOException) { }
        }
    }

    public void Dispose()
    {
        _shutdown.Cancel();
        // In-flight calls observe the token; disposal does not block the game thread.
    }
}
