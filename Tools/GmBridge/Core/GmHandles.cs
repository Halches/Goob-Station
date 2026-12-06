using System;
using System.Collections.Generic;

namespace Content.GmBridge;

public sealed class GmHandles
{
    private readonly Dictionary<string, (object Target, string Fingerprint)> _entries = new();
    private string _snapshot = "";
    private double _observed;

    public string Begin(double now)
    {
        _entries.Clear();
        _observed = now;
        return _snapshot = Guid.NewGuid().ToString("N");
    }

    public string Add(object target, string fingerprint)
    {
        var id = _entries.Count.ToString();
        _entries.Add(id, (target, fingerprint));
        return id;
    }

    public object Resolve(string snapshot, string id, double now, Func<object, string> fingerprint, Func<object, bool> available)
    {
        if (snapshot != _snapshot || now - _observed > 30 || !_entries.TryGetValue(id, out var entry) ||
            !available(entry.Target) || fingerprint(entry.Target) != entry.Fingerprint)
            throw new InvalidOperationException("UI target is stale, changed or unavailable. Read ui again.");
        return entry.Target;
    }

    public void Clear() { _entries.Clear(); _snapshot = ""; }
}
