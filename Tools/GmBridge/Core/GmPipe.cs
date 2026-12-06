using System;
using System.IO;
using System.IO.Pipes;
using System.Text;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;

namespace Content.GmBridge;

public sealed class GmPipe : IDisposable
{
    public static readonly JsonSerializerOptions JsonOptions = new(JsonSerializerDefaults.Web);
    private readonly CancellationTokenSource _shutdown = new();
    private readonly Func<JsonElement, CancellationToken, Task<object?>> _execute;
    private readonly SemaphoreSlim _connections = new(16, 16);
    public string? Failure { get; private set; }

    public GmPipe(string name, Func<JsonElement, CancellationToken, Task<object?>> execute)
    {
        _execute = execute;
        _ = Task.Run(() => Listen(name, _shutdown.Token));
    }

    private async Task Listen(string name, CancellationToken cancellation)
    {
        try
        {
            while (!cancellation.IsCancellationRequested)
            {
                await _connections.WaitAsync(cancellation);
                NamedPipeServerStream? pipe = null;
                try
                {
                    pipe = new NamedPipeServerStream(name, PipeDirection.InOut, 16,
                        PipeTransmissionMode.Byte, PipeOptions.Asynchronous | PipeOptions.CurrentUserOnly);
                    await pipe.WaitForConnectionAsync(cancellation);
                    _ = ExchangeAndRelease(pipe, cancellation);
                }
                catch { pipe?.Dispose(); _connections.Release(); throw; }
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
                using var reader = new StreamReader(pipe, new UTF8Encoding(false, true), leaveOpen: true);
                await using var writer = new StreamWriter(pipe, new UTF8Encoding(false), leaveOpen: true);
                object response;
                try
                {
                    var body = new StringBuilder();
                    var character = new char[1];
                    while (await reader.ReadAsync(character.AsMemory(), cancellation) != 0)
                    {
                        if (character[0] == '\n') break;
                        if (body.Length >= 1024 * 1024) throw new ArgumentException("Request exceeds 1 MiB; use a file path for large resources.");
                        body.Append(character[0]);
                    }
                    using var json = JsonDocument.Parse(body.ToString());
                    var result = await _execute(json.RootElement.Clone(), cancellation);
                    response = new { ok = true, result };
                }
                catch (Exception e) when (e is not OperationCanceledException)
                {
                    response = new { ok = false, code = e.GetType().Name, error = e.Message };
                }
                await writer.WriteLineAsync(JsonSerializer.Serialize(response, JsonOptions).AsMemory(), cancellation);
                await writer.FlushAsync(cancellation);
                await reader.ReadAsync(new char[1].AsMemory(), cancellation);
            }
            catch (OperationCanceledException) when (timeout.IsCancellationRequested) { }
            catch (IOException) { }
        }
    }

    public void Dispose() => _shutdown.Cancel();
}
