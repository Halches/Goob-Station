using System;
using System.Collections.Generic;
using System.Linq;

namespace Content.GmBridge;

public readonly record struct GmCell(int X, int Y);

/// <summary>Plans dependency-safe native tile waves for an unordered network transport.</summary>
public static class GmTileStages
{
    public static GmCell Cell(GmPoint point, int tileSize)
    {
        if (tileSize <= 0) throw new ArgumentException("Grid tile size must be positive.");
        var x = Math.Floor((double)point.X / tileSize);
        var y = Math.Floor((double)point.Y / tileSize);
        if (!double.IsFinite(x) || !double.IsFinite(y) || x < int.MinValue || x > int.MaxValue || y < int.MinValue || y > int.MaxValue)
            throw new ArgumentException("Position is outside the native integer tile range.");
        return new GmCell((int)x, (int)y);
    }

    public static int[][] Plan(IReadOnlyList<GmCell> cells, Func<GmCell, bool> occupied, bool removing)
    {
        var indices = new Dictionary<GmCell, int>();
        for (var i = 0; i < cells.Count; i++)
            if (!indices.TryAdd(cells[i], i)) throw new ArgumentException("Tile placement positions must select distinct tile indices.");
        var cache = new Dictionary<GmCell, bool>();
        bool Exists(GmCell cell)
        {
            if (!cache.TryGetValue(cell, out var value)) cache[cell] = value = occupied(cell);
            return value;
        }

        var stages = new List<int[]>();
        if (!removing)
        {
            var pending = Enumerable.Range(0, cells.Count).ToList();
            var confirmed = new HashSet<GmCell>();
            while (pending.Count != 0)
            {
                var stage = pending.Where(i => Exists(cells[i]) ||
                    Neighbours(cells[i]).Any(c => confirmed.Contains(c) || Exists(c))).ToArray();
                if (stage.Length == 0)
                    throw new ArgumentException("Requested tiles cannot connect to existing grid tiles. Include a connecting floor path.");
                stages.Add(stage);
                foreach (var i in stage) { confirmed.Add(cells[i]); pending.Remove(i); }
            }
            return stages.ToArray();
        }

        var distances = Enumerable.Repeat(-1, cells.Count).ToArray();
        var frontier = new Queue<int>();
        for (var i = 0; i < cells.Count; i++)
            if (Exists(cells[i]) && Neighbours(cells[i]).Any(c => !indices.ContainsKey(c) && Exists(c)))
            { distances[i] = 0; frontier.Enqueue(i); }
        while (frontier.TryDequeue(out var index))
            foreach (var neighbour in Neighbours(cells[index]))
                if (indices.TryGetValue(neighbour, out var next) && distances[next] == -1 && Exists(neighbour))
                { distances[next] = distances[index] + 1; frontier.Enqueue(next); }
        var unanchored = Enumerable.Range(0, cells.Count).Where(i => Exists(cells[i]) && distances[i] == -1).ToArray();
        if (unanchored.Length != 0 && cells.Count != 1)
            throw new ArgumentException("Erased tile patch has no retained floor support. Use an explicit grid deletion or smaller reviewed action.");
        var noChange = Enumerable.Range(0, cells.Count).Where(i => !Exists(cells[i])).ToArray();
        for (var distance = Math.Max(0, distances.DefaultIfEmpty(0).Max()); distance >= 0; distance--)
        {
            var stage = Enumerable.Range(0, cells.Count).Where(i => distances[i] == distance).ToArray();
            if (stages.Count == 0) stage = stage.Concat(noChange).Concat(unanchored).Order().ToArray();
            if (stage.Length != 0) stages.Add(stage);
        }
        return stages.ToArray();
    }

    private static IEnumerable<GmCell> Neighbours(GmCell cell)
    {
        if (cell.X > int.MinValue) yield return new GmCell(cell.X - 1, cell.Y);
        if (cell.X < int.MaxValue) yield return new GmCell(cell.X + 1, cell.Y);
        if (cell.Y > int.MinValue) yield return new GmCell(cell.X, cell.Y - 1);
        if (cell.Y < int.MaxValue) yield return new GmCell(cell.X, cell.Y + 1);
    }
}
