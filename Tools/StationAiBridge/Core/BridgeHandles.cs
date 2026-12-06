using System;
using System.Collections.Generic;

namespace Content.StationAiBridge;

/// <summary>Handles refer to actual observed objects, never to mutable UI-tree positions.</summary>
public sealed class BridgeHandles
{
    private readonly Dictionary<string, (object Target, string Fingerprint)> _entries = new();
    private double _observed;
    public string Snapshot { get; private set; } = "";

    public string Begin(double now)
    {
        _entries.Clear();
        _observed = now;
        return Snapshot = Guid.NewGuid().ToString("N");
    }

    public string Add(object target, string fingerprint)
    {
        var id = Snapshot + ":" + _entries.Count;
        _entries.Add(id, (target, fingerprint));
        return id;
    }

    public object Resolve(string snapshot, string id, double now, Func<object, string> fingerprint, Func<object, bool> available)
    {
        Validate(snapshot, now);
        if (!_entries.TryGetValue(id, out var entry) || !available(entry.Target) || fingerprint(entry.Target) != entry.Fingerprint)
            throw new InvalidOperationException("Observed target changed or disappeared. Observe again.");
        return entry.Target;
    }

    public void Validate(string snapshot, double now)
    {
        if (snapshot != Snapshot || now - _observed > 30)
            throw new InvalidOperationException("Observation is stale. Observe again.");
    }
}
