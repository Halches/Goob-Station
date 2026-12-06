using System;
using System.Collections.Generic;
using System.Linq;

namespace Content.StationAiBridge;

public sealed class BridgeInputLease
{
    private readonly Dictionary<string, (double Until, Action Release)> _held = new();

    public void Begin(string key, int milliseconds, double now, Action press, Action release)
    {
        if (milliseconds is < 0 or > 1000) throw new ArgumentException("holdMs must be 0–1000.");
        if (_held.Remove(key, out var previous)) previous.Release();
        press();
        if (milliseconds == 0) release();
        else _held[key] = (now + milliseconds / 1000d, release);
    }

    public void Tick(double now)
    {
        foreach (var (key, input) in _held.ToArray())
            if (now >= input.Until) { _held.Remove(key); input.Release(); }
    }

    public void ReleaseAll()
    {
        var entries = _held.Values.ToArray();
        _held.Clear();
        foreach (var entry in entries) entry.Release();
    }
}
