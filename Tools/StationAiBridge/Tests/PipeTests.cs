using System.IO.Pipes;
using System.Text;
using System.Text.Json;
using Content.StationAiBridge;
using NUnit.Framework;

namespace StationAiBridge.Tests;

[TestFixture]
public sealed class PipeTests
{
    [Test]
    public async Task ExchangesJsonWithoutServerAndSurvivesBadRequest()
    {
        var name = "SS14.StationAi.Test." + Guid.NewGuid().ToString("N");
        using var server = new BridgePipe(name, (request, _) => Task.FromResult<object?>(new { op = request.GetProperty("op").GetString() }));
        Assert.That((await Exchange(name, "{bad")).GetProperty("ok").GetBoolean(), Is.False);
        var reply = await Exchange(name, "{\"op\":\"status\"}");
        Assert.That(reply.GetProperty("ok").GetBoolean(), Is.True);
        Assert.That(reply.GetProperty("result").GetProperty("op").GetString(), Is.EqualTo("status"));
    }

    [Test]
    public async Task StopRequestCanPassWhileAnotherCallerWaits()
    {
        var name = "SS14.StationAi.Test." + Guid.NewGuid().ToString("N");
        var waiting = new TaskCompletionSource();
        var release = new TaskCompletionSource();
        using var server = new BridgePipe(name, async (request, cancellation) =>
        {
            if (request.GetProperty("op").GetString() == "wait")
            {
                waiting.SetResult();
                await release.Task.WaitAsync(cancellation);
            }
            else
                release.TrySetResult();
            return "done";
        });
        var pending = Exchange(name, "{\"op\":\"wait\"}");
        await waiting.Task.WaitAsync(TimeSpan.FromSeconds(5));
        Assert.That((await Exchange(name, "{\"op\":\"stop\"}")).GetProperty("ok").GetBoolean(), Is.True);
        Assert.That((await pending).GetProperty("ok").GetBoolean(), Is.True);
    }

    private static async Task<JsonElement> Exchange(string name, string body)
    {
        await using var client = new NamedPipeClientStream(".", name, PipeDirection.InOut, PipeOptions.Asynchronous);
        await client.ConnectAsync(5000);
        await using var writer = new StreamWriter(client, new UTF8Encoding(false), leaveOpen: true) { AutoFlush = true };
        using var reader = new StreamReader(client, Encoding.UTF8, leaveOpen: true);
        await writer.WriteLineAsync(body);
        var line = await reader.ReadLineAsync().WaitAsync(TimeSpan.FromSeconds(5));
        using var json = JsonDocument.Parse(line!);
        return json.RootElement.Clone();
    }

    [Test]
    public async Task ConnectionBurstDoesNotPermanentlyStopListener()
    {
        var name = "SS14.StationAi.Test." + Guid.NewGuid().ToString("N");
        var release = new TaskCompletionSource();
        var entered = new TaskCompletionSource();
        var count = 0;
        using var server = new BridgePipe(name, async (_, cancellation) =>
        {
            if (Interlocked.Increment(ref count) == 7) entered.TrySetResult();
            await release.Task.WaitAsync(cancellation);
            return "done";
        });
        var requests = Enumerable.Range(0, 8).Select(_ => Exchange(name, "{\"op\":\"wait\"}")).ToArray();
        await entered.Task.WaitAsync(TimeSpan.FromSeconds(5));
        await Task.Delay(100);
        release.SetResult();
        await Task.WhenAll(requests);
        Assert.That(server.Failure, Is.Null);
        Assert.That((await Exchange(name, "{\"op\":\"status\"}")).GetProperty("ok").GetBoolean(), Is.True);
    }
}
