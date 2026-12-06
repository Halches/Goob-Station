using Content.GmBridge;
using NUnit.Framework;

namespace GmBridge.Tests;

[TestFixture]
public sealed class GmTileStagesTests
{
    [Test]
    public void TileCoordinatesUseFloorAndTheActualGridTileSize()
    {
        Assert.That(GmTileStages.Cell(new GmPoint(-.1f, 3.9f), 2), Is.EqualTo(new GmCell(-1, 1)));
        Assert.That(GmTileStages.Cell(new GmPoint(.1f, .9f), 1), Is.EqualTo(new GmCell(0, 0)));
        Assert.That(GmTileStages.Cell(new GmPoint(.9f, .1f), 1), Is.EqualTo(new GmCell(0, 0)));
        Assert.That(() => GmTileStages.Cell(new GmPoint(float.MaxValue, 0), 1), Throws.ArgumentException);
    }

    [Test]
    public void AddingARowNeverDependsOnAnotherPacketInTheSameWave()
    {
        var targets = new[] { new GmCell(3, 0), new GmCell(1, 0), new GmCell(2, 0) };
        var occupied = new HashSet<GmCell> { new(0, 0) };
        var stages = GmTileStages.Plan(targets, occupied.Contains, false);
        Assert.That(stages, Is.EqualTo(new[] { new[] { 1 }, new[] { 2 }, new[] { 0 } }));
    }

    [Test]
    public void EveryPermutationInsideAnAdditionWaveKeepsTheOriginalGridConnected()
    {
        var targets = (from x in Enumerable.Range(0, 9) from y in Enumerable.Range(0, 9)
            where (x, y) != (0, 0) select new GmCell(x, y)).Reverse().ToArray();
        var occupied = new HashSet<GmCell> { new(0, 0) };
        var stages = GmTileStages.Plan(targets, occupied.Contains, false);
        Assert.That(stages.Sum(s => s.Length), Is.EqualTo(80));
        foreach (var stage in stages)
        {
            // All wave members must already have a cardinal neighbour before ANY is applied.
            foreach (var i in stage)
                Assert.That(Neighbours(targets[i]).Any(occupied.Contains), Is.True, $"Unsupported tile {targets[i]}");
            foreach (var i in stage.Reverse()) occupied.Add(targets[i]);
        }
        Assert.That(occupied.Count, Is.EqualTo(81));
    }

    [Test]
    public void ALongHoleIsFilledFromBothExistingEdges()
    {
        var targets = new[] { new GmCell(1, 0), new GmCell(2, 0), new GmCell(3, 0), new GmCell(4, 0), new GmCell(5, 0) };
        var support = new HashSet<GmCell> { new(0, 0), new(6, 0) };
        Assert.That(GmTileStages.Plan(targets, support.Contains, false),
            Is.EqualTo(new[] { new[] { 0, 4 }, new[] { 1, 3 }, new[] { 2 } }));
    }

    [Test]
    public void ADisconnectedRequestIsRejectedBeforeAnyPlacementCanBeDispatched()
    {
        var targets = new[] { new GmCell(1, 0), new GmCell(9, 9) };
        Assert.That(() => GmTileStages.Plan(targets, c => c == new GmCell(0, 0), false), Throws.ArgumentException);
    }

    [Test]
    public void TwoDistinctPositionsInTheSameTileCannotRaceEachOther()
    {
        Assert.That(() => GmTileStages.Plan(new[] { new GmCell(0, 0), new GmCell(0, 0) }, _ => true, false), Throws.ArgumentException);
    }

    [Test]
    public void RemovingAnInteriorPatchLeavesEveryUnremovedTileConnectedToTheFixedRing()
    {
        var existing = (from x in Enumerable.Range(0, 7) from y in Enumerable.Range(0, 7) select new GmCell(x, y)).ToHashSet();
        var targets = (from x in Enumerable.Range(1, 5) from y in Enumerable.Range(1, 5) select new GmCell(x, y)).ToArray();
        var stages = GmTileStages.Plan(targets, existing.Contains, true);
        Assert.That(stages[0].Select(i => targets[i]), Is.EqualTo(new[] { new GmCell(3, 3) }));
        foreach (var stage in stages)
        foreach (var i in stage.Reverse())
        {
            existing.Remove(targets[i]);
            Assert.That(Connected(existing, new GmCell(0, 0)), Is.True, "Unordered removal stranded a temporary island");
        }
        Assert.That(existing.Count, Is.EqualTo(24));
    }

    [Test]
    public void ReplacingExistingNonzeroTilesDoesNotRequireAConnectingCorridor()
    {
        var targets = new[] { new GmCell(-100, 100), new GmCell(100, -100) };
        Assert.That(GmTileStages.Plan(targets, _ => true, false), Is.EqualTo(new[] { new[] { 0, 1 } }));
    }

    [Test]
    public void ADeliberateSingleBridgeEraseRemainsANativeAction()
    {
        Assert.That(GmTileStages.Plan(new[] { new GmCell(1, 0) }, c => c.Y == 0 && c.X is >= 0 and <= 2, true),
            Is.EqualTo(new[] { new[] { 0 } }));
    }

    [Test]
    public void ErasingAnEntireUnanchoredPatchIsRejectedRatherThanCreatingUnknownIslands()
    {
        var targets = new[] { new GmCell(0, 0), new GmCell(1, 0), new GmCell(2, 0) };
        Assert.That(() => GmTileStages.Plan(targets, targets.Contains, true), Throws.ArgumentException);
    }

    private static IEnumerable<GmCell> Neighbours(GmCell c) =>
        new[] { new GmCell(c.X - 1, c.Y), new GmCell(c.X + 1, c.Y), new GmCell(c.X, c.Y - 1), new GmCell(c.X, c.Y + 1) };

    private static bool Connected(HashSet<GmCell> cells, GmCell seed)
    {
        var found = new HashSet<GmCell> { seed };
        var queue = new Queue<GmCell>();
        queue.Enqueue(seed);
        while (queue.TryDequeue(out var c))
            foreach (var n in Neighbours(c).Where(cells.Contains))
                if (found.Add(n)) queue.Enqueue(n);
        return found.Count == cells.Count;
    }
}
