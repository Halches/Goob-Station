using System.IO.Pipes;
using System.Text;
using System.Text.Json;
using Content.GmBridge;
using NUnit.Framework;

namespace GmBridge.Tests;

[TestFixture]
public sealed class GmPipeTests
{
    [Test]
    public async Task ListenerDoesNotCaptureConstructingSynchronizationContext()
    {
        var name = "SS14.Gm.Test." + Guid.NewGuid().ToString("N");
        var previous = SynchronizationContext.Current;
        GmPipe server;
        try
        {
            SynchronizationContext.SetSynchronizationContext(new DormantContext());
            server = new GmPipe(name, (_, _) => Task.FromResult<object?>("ready"));
        }
        finally { SynchronizationContext.SetSynchronizationContext(previous); }
        using (server)
            Assert.That((await Exchange(name, "{}")).GetProperty("ok").GetBoolean(), Is.True);
    }

    [Test]
    public async Task SaturatedConnectionsRecoverWithoutLosingListener()
    {
        var name = "SS14.Gm.Test." + Guid.NewGuid().ToString("N");
        using var server = new GmPipe(name, (_, _) => Task.FromResult<object?>("ready"));
        var clients = new List<NamedPipeClientStream>();
        try
        {
            for (var i = 0; i < 16; i++)
            {
                var client = new NamedPipeClientStream(".", name, PipeDirection.InOut, PipeOptions.Asynchronous);
                clients.Add(client);
                await client.ConnectAsync(5000);
                await client.WriteAsync(Encoding.UTF8.GetBytes("{}\n"));
                using var reader = new StreamReader(client, Encoding.UTF8, leaveOpen: true);
                Assert.That(await reader.ReadLineAsync().WaitAsync(TimeSpan.FromSeconds(5)), Does.Contain("\"ok\":true"));
            }
        }
        finally { foreach (var client in clients) client.Dispose(); }
        Assert.That((await Exchange(name, "{}")).GetProperty("ok").GetBoolean(), Is.True);
        Assert.That(server.Failure, Is.Null);
    }

    private sealed class DormantContext : SynchronizationContext
    {
        public override void Post(SendOrPostCallback callback, object? state) { }
    }

    [Test]
    public async Task RealPipeReturnsJsonAndRecoversAfterBadRequest()
    {
        var name = "SS14.Gm.Test." + Guid.NewGuid().ToString("N");
        using var server = new GmPipe(name, (request, _) => Task.FromResult<object?>(new { op = request.GetProperty("op").GetString() }));
        var bad = await Exchange(name, "not json");
        Assert.That(bad.GetProperty("ok").GetBoolean(), Is.False);
        var good = await Exchange(name, "{\"op\":\"status\"}");
        Assert.That(good.GetProperty("ok").GetBoolean(), Is.True);
        Assert.That(good.GetProperty("result").GetProperty("op").GetString(), Is.EqualTo("status"));
    }

    [Test]
    public async Task WaitingClientDoesNotBlockAnotherClient()
    {
        var name = "SS14.Gm.Test." + Guid.NewGuid().ToString("N");
        var entered = new TaskCompletionSource();
        var release = new TaskCompletionSource<object?>();
        using var server = new GmPipe(name, (request, _) =>
        {
            if (request.GetProperty("op").GetString() != "wait") return Task.FromResult<object?>("ready");
            entered.SetResult();
            return release.Task;
        });
        var waiting = Exchange(name, "{\"op\":\"wait\"}");
        await entered.Task.WaitAsync(TimeSpan.FromSeconds(5));
        var status = await Exchange(name, "{\"op\":\"status\"}").WaitAsync(TimeSpan.FromSeconds(5));
        Assert.That(status.GetProperty("result").GetString(), Is.EqualTo("ready"));
        release.SetResult("done");
        Assert.That((await waiting).GetProperty("result").GetString(), Is.EqualTo("done"));
    }

    private static async Task<JsonElement> Exchange(string name, string text)
    {
        await using var pipe = new NamedPipeClientStream(".", name, PipeDirection.InOut, PipeOptions.Asynchronous);
        await pipe.ConnectAsync(5000);
        await using var writer = new StreamWriter(pipe, new UTF8Encoding(false), leaveOpen: true) { AutoFlush = true };
        using var reader = new StreamReader(pipe, Encoding.UTF8, leaveOpen: true);
        await writer.WriteLineAsync(text);
        var reply = await reader.ReadLineAsync().WaitAsync(TimeSpan.FromSeconds(5));
        using var json = JsonDocument.Parse(reply!);
        return json.RootElement.Clone();
    }
}
