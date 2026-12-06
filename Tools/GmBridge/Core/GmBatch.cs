using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;

namespace Content.GmBridge;

public readonly record struct GmBounds(int MinX, int MinY, int MaxX, int MaxY);
public readonly record struct GmPoint(float X, float Y);
public sealed record GmPlacement(string Parent, GmPoint[] Positions, string? Tile, string? Prototype, string? Direction);
public sealed record GmWrite(string Path, string Value);

public static class GmBatch
{
    public static GmBounds Bounds(GmRequest request)
    {
        var values = Array(request.Body, "bounds", 4, 4);
        var bounds = new int[4];
        for (var i = 0; i < 4; i++)
        {
            if (values[i].ValueKind != JsonValueKind.Number || !values[i].TryGetInt32(out bounds[i]))
                throw new ArgumentException("bounds must contain four integer tile indices.");
        }
        var width = (long)bounds[2] - bounds[0] + 1;
        var height = (long)bounds[3] - bounds[1] + 1;
        if (width <= 0 || height <= 0 || width > 4096 || height > 4096 || width * height > 4096)
            throw new ArgumentException("bounds are inclusive, ordered and limited to 4096 cells.");
        return new GmBounds(bounds[0], bounds[1], bounds[2], bounds[3]);
    }

    public static GmPlacement Placement(GmRequest request)
    {
        var parent = Text(request.Body, "parent");
        var tile = request.Has("tile") ? Text(request.Body, "tile") : null;
        var prototype = request.Has("prototype") ? Text(request.Body, "prototype") : null;
        if ((tile == null) == (prototype == null))
            throw new ArgumentException("Supply exactly one of tile or prototype.");
        var points = Array(request.Body, "positions").Select(p => new GmPoint(Number(p, "x"), Number(p, "y"))).ToArray();
        if (points.Distinct().Count() != points.Length)
            throw new ArgumentException("positions must be unique.");
        return new GmPlacement(parent, points, tile, prototype, request.Has("direction") ? Text(request.Body, "direction") : null);
    }

    public static string[] Paths(GmRequest request) => Array(request.Body, "paths").Select(p => Text(p)).ToArray();

    public static GmWrite[] Writes(GmRequest request)
    {
        var writes = Array(request.Body, "items").Select(p => new GmWrite(Text(p, "path"), Text(p, "value", true))).ToArray();
        if (writes.Select(p => p.Path).Distinct(StringComparer.Ordinal).Count() != writes.Length)
            throw new ArgumentException("Write paths must be unique to avoid ordering-dependent native writes.");
        return writes;
    }

    public static string Side(GmRequest request)
    {
        var side = request.Has("side") ? Text(request.Body, "side") : "server";
        return side is "client" or "server" ? side : throw new ArgumentException("side must be client or server.");
    }

    private static JsonElement[] Array(JsonElement body, string name, int minimum = 1, int maximum = 512)
    {
        if (body.ValueKind != JsonValueKind.Object || !body.TryGetProperty(name, out var array) || array.ValueKind != JsonValueKind.Array ||
            array.GetArrayLength() < minimum || array.GetArrayLength() > maximum)
            throw new ArgumentException($"'{name}' must be an array with {minimum}–{maximum} items.");
        return array.EnumerateArray().ToArray();
    }

    private static string Text(JsonElement body, string name, bool allowEmpty = false)
    {
        if (body.ValueKind != JsonValueKind.Object || !body.TryGetProperty(name, out var value))
            throw new ArgumentException($"'{name}' is required.");
        return Text(value, allowEmpty);
    }

    private static string Text(JsonElement value, bool allowEmpty = false)
    {
        if (value.ValueKind != JsonValueKind.String || !allowEmpty && string.IsNullOrWhiteSpace(value.GetString()))
            throw new ArgumentException("Expected a nonempty string.");
        return value.GetString()!;
    }

    private static float Number(JsonElement body, string name)
    {
        if (body.ValueKind != JsonValueKind.Object || !body.TryGetProperty(name, out var value) || value.ValueKind != JsonValueKind.Number ||
            !value.TryGetSingle(out var number) || !float.IsFinite(number))
            throw new ArgumentException($"'{name}' must be a finite number.");
        return number;
    }

    /// <summary>Native requests are pipelined in bounded waves; failures never trigger retries.</summary>
    public static async Task<TResult[]> Run<T, TResult>(IReadOnlyList<T> items, Func<T, Task<TResult>> dispatch,
        Action checkContext, CancellationToken cancellation)
    {
        var results = new TResult[items.Count];
        for (var start = 0; start < items.Count; start += 16)
        {
            var count = Math.Min(16, items.Count - start);
            var pending = new List<Task<TResult>>(count);
            try
            {
                for (var offset = 0; offset < count; offset++)
                {
                    cancellation.ThrowIfCancellationRequested();
                    checkContext();
                    pending.Add(Send(items[start + offset]));
                }
            }
            catch
            {
                // Already-dispatched requests can still finish; observe their exceptions without resending.
                _ = Task.WhenAll(pending).ContinueWith(t => { _ = t.Exception; }, TaskContinuationOptions.OnlyOnFaulted);
                throw;
            }
            var wave = await Task.WhenAll(pending).WaitAsync(cancellation);
            cancellation.ThrowIfCancellationRequested();
            checkContext();
            System.Array.Copy(wave, 0, results, start, count);
        }
        return results;

        async Task<TResult> Send(T item) => await dispatch(item);
    }
}
