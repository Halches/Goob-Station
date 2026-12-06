using System.Text.Json;
using Content.GmBridge;
using NUnit.Framework;

namespace GmBridge.Tests;

[TestFixture]
public sealed class GmBatchTests
{
    private static GmRequest Request(string json) => new(JsonDocument.Parse(json).RootElement.Clone());

    [Test]
    public void BoundsAreInclusiveAndPermitAnExactly4096CellRegion()
    {
        Assert.That(GmBatch.Bounds(Request("{\"bounds\":[-32,10,31,73]}")), Is.EqualTo(new GmBounds(-32, 10, 31, 73)));
        Assert.That(GmBatch.Bounds(Request("{\"bounds\":[7,9,7,9]}")), Is.EqualTo(new GmBounds(7, 9, 7, 9)));
    }

    [TestCase("[0,0,64,63]")]
    [TestCase("[1,0,0,1]")]
    [TestCase("[0,2,1,1]")]
    [TestCase("[-2147483648,0,2147483647,1]")]
    [TestCase("[0,0,1]")]
    [TestCase("[0,0,1,2,3]")]
    [TestCase("[0,0,1.5,2]")]
    public void InvalidBoundsCannotTriggerUnboundedGridReads(string bounds) =>
        Assert.That(() => GmBatch.Bounds(Request("{\"bounds\":" + bounds + "}")), Throws.ArgumentException);

    [Test]
    public void PlacementRetainsExplicitParentAndFractionalGridCoordinates()
    {
        var result = GmBatch.Placement(Request("{\"parent\":\"73\",\"tile\":\"Plating\",\"positions\":[{\"x\":-8.5,\"y\":2.5}]}"));
        Assert.That(result.Parent, Is.EqualTo("73"));
        Assert.That(result.Positions, Is.EqualTo(new[] { new GmPoint(-8.5f, 2.5f) }));
        Assert.That(result.Tile, Is.EqualTo("Plating"));
        Assert.That(result.Prototype, Is.Null);
    }

    [TestCase("{\"parent\":\"73\",\"positions\":[{\"x\":0,\"y\":0}]}")]
    [TestCase("{\"parent\":\"73\",\"tile\":\"Plating\",\"prototype\":\"WallSolid\",\"positions\":[{\"x\":0,\"y\":0}]}")]
    [TestCase("{\"tile\":\"Plating\",\"positions\":[{\"x\":0,\"y\":0}]}")]
    [TestCase("{\"parent\":\"73\",\"tile\":\"Plating\",\"positions\":[]}")]
    [TestCase("{\"parent\":\"73\",\"tile\":\"Plating\",\"positions\":[{\"x\":0,\"y\":0},{\"x\":-0,\"y\":0}]}")]
    [TestCase("{\"parent\":\"73\",\"tile\":\"Plating\",\"positions\":[{\"x\":1e100,\"y\":0}]}")]
    [TestCase("{\"parent\":\"73\",\"tile\":\"Plating\",\"positions\":[{\"x\":0}]}")]
    [TestCase("{\"parent\":\"73\",\"tile\":\"Plating\",\"positions\":[{\"x\":\"NaN\",\"y\":0}]}")]
    public void InvalidPlacementIsRejectedAsAWholeBeforeDispatch(string json) =>
        Assert.That(() => GmBatch.Placement(Request(json)), Throws.ArgumentException);

    [Test]
    public void PlacementBatchLimitIs512()
    {
        var points = Enumerable.Range(0, 513).Select(x => new { x, y = 0 }).ToArray();
        Assert.That(() => GmBatch.Placement(Request(JsonSerializer.Serialize(new { parent = "73", tile = "Plating", positions = points.Take(512) }))), Throws.Nothing);
        Assert.That(() => GmBatch.Placement(Request(JsonSerializer.Serialize(new { parent = "73", tile = "Plating", positions = points }))), Throws.ArgumentException);
    }

    [Test]
    public void VvReadsPreserveOrderAndDuplicatePathsWhileWritesRetainEmptyYamlStrings()
    {
        Assert.That(GmBatch.Paths(Request("{\"paths\":[\"a\",\"b\",\"a\"]}")), Is.EqualTo(new[] { "a", "b", "a" }));
        Assert.That(GmBatch.Writes(Request("{\"items\":[{\"path\":\"a\",\"value\":\"[1.2, 3.4]\"},{\"path\":\"b\",\"value\":\"\"}]}")),
            Is.EqualTo(new[] { new GmWrite("a", "[1.2, 3.4]"), new GmWrite("b", "") }));
    }

    [TestCase("{\"paths\":[]}")]
    [TestCase("{\"paths\":[\"a\",\" \"]}")]
    [TestCase("{\"paths\":[null]}")]
    [TestCase("{\"paths\":[1]}")]
    public void EmptyOrNullVvReadBatchesAreRejected(string json) =>
        Assert.That(() => GmBatch.Paths(Request(json)), Throws.ArgumentException);

    [TestCase("{\"items\":[]}")]
    [TestCase("{\"items\":[{\"path\":\"a\",\"value\":null}]}")]
    [TestCase("{\"items\":[{\"path\":\"a\"}]}")]
    [TestCase("{\"items\":[{\"path\":\" \",\"value\":\"1\"}]}")]
    [TestCase("{\"items\":[{\"path\":\"a\",\"value\":\"1\"},{\"path\":\"a\",\"value\":\"2\"}]}")]
    public void AmbiguousOrMalformedVvWritesAreRejected(string json) =>
        Assert.That(() => GmBatch.Writes(Request(json)), Throws.ArgumentException);

    [Test]
    public void BothVvBatchLimitsAre512()
    {
        var paths = Enumerable.Range(0, 513).Select(x => "p/" + x).ToArray();
        Assert.That(() => GmBatch.Paths(Request(JsonSerializer.Serialize(new { paths = paths.Take(512) }))), Throws.Nothing);
        Assert.That(() => GmBatch.Paths(Request(JsonSerializer.Serialize(new { paths }))), Throws.ArgumentException);
        Assert.That(() => GmBatch.Writes(Request(JsonSerializer.Serialize(new { items = paths.Take(512).Select(path => new { path, value = "0" }) }))), Throws.Nothing);
        Assert.That(() => GmBatch.Writes(Request(JsonSerializer.Serialize(new { items = paths.Select(path => new { path, value = "0" }) }))), Throws.ArgumentException);
    }

    [Test]
    public void VvSideDefaultsToServerButRejectsTypos()
    {
        Assert.That(GmBatch.Side(Request("{}")), Is.EqualTo("server"));
        Assert.That(GmBatch.Side(Request("{\"side\":\"client\"}")), Is.EqualTo("client"));
        Assert.That(() => GmBatch.Side(Request("{\"side\":\"sever\"}")), Throws.ArgumentException);
    }

    [Test]
    public async Task RemoteReadsHaveAtMost16InFlightAndPreserveOrderedNullResults()
    {
        var pending = Enumerable.Range(0, 17).Select(_ => new TaskCompletionSource<string?>()).ToArray();
        var sent = new List<int>();
        var running = GmBatch.Run(Enumerable.Range(0, 17).ToArray(), i => { sent.Add(i); return pending[i].Task; }, () => { }, CancellationToken.None);
        Assert.That(sent, Is.EqualTo(Enumerable.Range(0, 16)));
        for (var i = 15; i >= 0; i--) pending[i].SetResult(i == 4 ? null : i.ToString());
        pending[16].SetResult("16");
        var result = await running;
        Assert.That(result[0], Is.EqualTo("0"));
        Assert.That(result[4], Is.Null);
        Assert.That(result[15], Is.EqualTo("15"));
        Assert.That(result[16], Is.EqualTo("16"));
    }

    [Test]
    public void ContextChangeDuringNativeWavePreventsEveryLaterWave()
    {
        using var session = new GmSession(() => { });
        session.SetContext("one", true);
        var token = session.Token;
        var sent = new List<int>();
        var gate = new TaskCompletionSource<int>();
        var running = GmBatch.Run(Enumerable.Range(0, 33).ToArray(), i => { sent.Add(i); return gate.Task; },
            () => { if (session.Token != token) throw new InvalidOperationException("stale context"); }, CancellationToken.None);
        session.SetContext("two", true);
        gate.SetResult(1);
        Assert.ThrowsAsync<InvalidOperationException>(async () => await running);
        Assert.That(sent.Count, Is.EqualTo(16));
    }

    [Test]
    public void CancelledBatchDoesNotDispatchAnyNativeRequests()
    {
        var sent = new List<int>();
        using var cancellation = new CancellationTokenSource();
        cancellation.Cancel();
        Assert.ThrowsAsync<OperationCanceledException>(async () => await GmBatch.Run(new[] { 1 }, i => { sent.Add(i); return Task.FromResult(i); }, () => { }, cancellation.Token));
        Assert.That(sent, Is.Empty);
    }

    [Test]
    public void NativeFailureIsNotRetriedOrConvertedToAnAcknowledgement()
    {
        var sent = new List<int>();
        Assert.ThrowsAsync<UnauthorizedAccessException>(async () => await GmBatch.Run(Enumerable.Range(0, 33).ToArray(), i =>
        { sent.Add(i); return Task.FromException<int>(new UnauthorizedAccessException("native denied")); }, () => { }, CancellationToken.None));
        Assert.That(sent.Distinct().Count(), Is.EqualTo(sent.Count));
        Assert.That(sent.Count, Is.LessThanOrEqualTo(16));
    }
}
