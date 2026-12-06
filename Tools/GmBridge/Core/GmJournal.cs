using System;
using System.Collections.Generic;
using System.Linq;

namespace Content.GmBridge;

public sealed record GmEvent(long Id, DateTimeOffset At, string Kind, object? Data);
public sealed record GmDelta(long Cursor, bool ResyncRequired, GmEvent[] Events);

public sealed class GmJournal
{
    private readonly Queue<GmEvent> _events = new();
    private readonly int _capacity;
    private long _cursor;
    public long Cursor => _cursor;

    public GmJournal(int capacity = 4096)
    {
        if (capacity < 1) throw new ArgumentOutOfRangeException(nameof(capacity));
        _capacity = capacity;
    }

    public GmEvent Add(string kind, object? data)
    {
        var entry = new GmEvent(++_cursor, DateTimeOffset.UtcNow, kind, data);
        _events.Enqueue(entry);
        if (_events.Count > _capacity) _events.Dequeue();
        return entry;
    }

    public GmDelta Read(long after)
    {
        var oldest = _events.TryPeek(out var first) ? first.Id : _cursor + 1;
        return new GmDelta(_cursor, after < oldest - 1 || after > _cursor,
            _events.Where(e => e.Id > after).ToArray());
    }

    public void Clear() => _events.Clear();
}
