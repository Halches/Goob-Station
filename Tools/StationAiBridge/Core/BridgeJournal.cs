using System;
using System.Collections.Generic;
using System.Linq;

namespace Content.StationAiBridge;

public sealed record BridgeEvent(long Id, DateTimeOffset At, string Kind, object? Data);
public sealed record BridgeDelta(long Cursor, bool ResyncRequired, BridgeEvent[] Events);

public sealed class BridgeJournal
{
    private readonly int _capacity;
    private readonly Queue<BridgeEvent> _events = new();
    private long _cursor;
    public long Cursor => _cursor;

    public BridgeJournal(int capacity = 4096)
    {
        if (capacity < 1)
            throw new ArgumentOutOfRangeException(nameof(capacity));
        _capacity = capacity;
    }

    public BridgeEvent Add(string kind, object? data)
    {
        var entry = new BridgeEvent(++_cursor, DateTimeOffset.UtcNow, kind, data);
        _events.Enqueue(entry);
        if (_events.Count > _capacity)
            _events.Dequeue();
        return entry;
    }

    public BridgeDelta Read(long after)
    {
        var oldest = _events.TryPeek(out var first) ? first.Id : _cursor + 1;
        return new BridgeDelta(_cursor, after < oldest - 1 || after > _cursor,
            _events.Where(e => e.Id > after).ToArray());
    }

    public void Clear() => _events.Clear();
}
