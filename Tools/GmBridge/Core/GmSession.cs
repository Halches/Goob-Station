using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;

namespace Content.GmBridge;

public sealed record GmOutcome(string Status, object? Data, object? Evidence = null);
public sealed record GmOperation(string Id, string Session, string Status, DateTimeOffset Started,
    DateTimeOffset? Finished = null, object? Result = null, object? Evidence = null, string? Error = null);

/// <summary>Local receipts are reserved before dispatch, including asynchronous operations.</summary>
public sealed class GmSession : IDisposable
{
    private readonly object _gate = new();
    private readonly SemaphoreSlim _serial = new(1, 1);
    private readonly Dictionary<string, Entry> _operations = new(StringComparer.Ordinal);
    private readonly Action _releaseInput;
    private CancellationTokenSource _context = new();
    private string? _identity;
    private bool _permitted;
    private bool _paused;
    private string _token = Guid.NewGuid().ToString("N");

    public string Token { get { lock (_gate) return _token; } }
    public bool Paused { get { lock (_gate) return _paused; } }
    public bool Permitted { get { lock (_gate) return _permitted; } }
    public event Action<GmOperation>? Completed;
    public event Action? Invalidated;

    public GmSession(Action releaseInput) => _releaseInput = releaseInput;

    public bool SetContext(string identity, bool permitted)
    {
        CancellationTokenSource? previous = null;
        lock (_gate)
        {
            if (_identity == identity && _permitted == permitted) return false;
            _identity = identity;
            _permitted = permitted;
            previous = Rotate();
        }
        previous.Cancel();
        _releaseInput();
        Invalidated?.Invoke();
        return true;
    }

    public void Pause() => Pause(null);

    public void Pause(string? session)
    {
        CancellationTokenSource previous;
        lock (_gate)
        {
            if (session != null) Validate(session, controlRequest: true);
            _paused = true;
            previous = Rotate();
        }
        previous.Cancel();
        _releaseInput();
        Invalidated?.Invoke();
    }

    public void Resume() => Resume(null);

    public void Resume(string? session)
    {
        CancellationTokenSource previous;
        lock (_gate)
        {
            if (session != null) Validate(session, controlRequest: true);
            _paused = false;
            previous = Rotate();
        }
        previous.Cancel();
        Invalidated?.Invoke();
    }

    private CancellationTokenSource Rotate()
    {
        var previous = _context;
        _context = new CancellationTokenSource();
        _token = Guid.NewGuid().ToString("N");
        return previous;
    }

    public Task<GmOperation> ExecuteAsync(string session, string operationId, string fingerprint,
        Func<CancellationToken, Task<object?>> action, Func<bool>? effectStarted = null, bool controlRequest = false, bool allowUnprivileged = false)
    {
        Entry entry;
        lock (_gate)
        {
            Validate(session, controlRequest, allowUnprivileged);
            if (string.IsNullOrWhiteSpace(operationId) || operationId.Length > 128)
                throw new ArgumentException("operationId must contain 1–128 characters.");
            if (_operations.TryGetValue(operationId, out var existing))
            {
                if (existing.Fingerprint != fingerprint)
                    throw new ArgumentException("operationId is already reserved for a different request.");
                return existing.Done.Task;
            }
            if (_operations.Count >= 8192)
                throw new InvalidOperationException("Operation history is full. Restart the opted-in client to begin a fresh history.");
            entry = new Entry(new GmOperation(operationId, session, "pending", DateTimeOffset.UtcNow),
                fingerprint, CancellationTokenSource.CreateLinkedTokenSource(_context.Token));
            _operations.Add(operationId, entry);
        }
        _ = Run(entry, action, effectStarted, controlRequest, allowUnprivileged);
        return entry.Done.Task;
    }

    private async Task Run(Entry entry, Func<CancellationToken, Task<object?>> action, Func<bool>? effectStarted, bool controlRequest, bool allowUnprivileged)
    {
        var acquired = false;
        var dispatched = false;
        try
        {
            await _serial.WaitAsync(entry.Cancel.Token);
            acquired = true;
            lock (_gate)
            {
                // Rotation can precede cancellation propagation to this operation's linked token.
                if (entry.Operation.Session != _token) throw new OperationCanceledException();
                Validate(entry.Operation.Session, controlRequest, allowUnprivileged);
                entry.Cancel.Token.ThrowIfCancellationRequested();
                entry.Operation = entry.Operation with { Status = "running" };
            }
            dispatched = true;
            var result = await action(entry.Cancel.Token).WaitAsync(entry.Cancel.Token);
            var outcome = result as GmOutcome;
            Complete(entry, outcome?.Status ?? "dispatched", outcome?.Data ?? result, outcome?.Evidence);
        }
        catch (OperationCanceledException)
        {
            Complete(entry, dispatched ? "unknown" : "cancelled", error: dispatched
                ? "Dispatch was interrupted. Observe the game before deciding whether to issue another change."
                : "Cancelled before dispatch.");
        }
        catch (UnauthorizedAccessException e) { Complete(entry, effectStarted?.Invoke() == true ? "unknown" : "denied", error: e.Message); }
        catch (Exception e) { Complete(entry, effectStarted?.Invoke() == true ? "unknown" : "failed", error: e.Message); }
        finally { if (acquired) _serial.Release(); }
    }

    private void Complete(Entry entry, string status, object? result = null, object? evidence = null, string? error = null)
    {
        GmOperation receipt;
        lock (_gate)
        {
            if (status is not ("pending" or "running" or "cancelled" or "denied" or "unknown" or "failed") &&
                (entry.Operation.Session != _token || entry.Cancel.IsCancellationRequested))
            {
                status = "unknown";
                error = "Connection/control context changed during dispatch; reconcile the effect before retrying.";
            }
            receipt = entry.Operation with { Status = status, Finished = DateTimeOffset.UtcNow, Result = result, Evidence = evidence, Error = error };
            entry.Operation = receipt;
        }
        entry.Done.TrySetResult(receipt);
        if (Completed is { } handlers)
            foreach (Action<GmOperation> handler in handlers.GetInvocationList())
                try { handler(receipt); } catch { /* A diagnostic subscriber cannot change the mutation outcome. */ }
    }

    public GmOperation Get(string operationId)
    {
        lock (_gate) return _operations.TryGetValue(operationId, out var entry)
            ? entry.Operation : throw new ArgumentException("Unknown operationId.");
    }

    public GmOperation[] Recent(int limit = 40)
    {
        lock (_gate) return _operations.Values.Select(x => x.Operation).TakeLast(Math.Clamp(limit, 1, 200)).ToArray();
    }

    public void Cancel(string operationId) => Cancel(operationId, null);

    public void Cancel(string operationId, string? session)
    {
        CancellationTokenSource cancellation;
        lock (_gate)
        {
            if (session != null) Validate(session, controlRequest: true);
            cancellation = _operations.TryGetValue(operationId, out var entry)
                ? entry.Cancel : throw new ArgumentException("Unknown operationId.");
        }
        cancellation.Cancel();
    }

    private void Validate(string token, bool controlRequest = false, bool allowUnprivileged = false)
    {
        if (token != _token || !controlRequest && (_paused || !_permitted && !allowUnprivileged))
            throw new InvalidOperationException("GM control is paused, permissions are unavailable, or the session is stale. Read status again.");
    }

    public void Dispose() => Pause();

    private sealed class Entry
    {
        public GmOperation Operation;
        public readonly string Fingerprint;
        public readonly CancellationTokenSource Cancel;
        public readonly TaskCompletionSource<GmOperation> Done = new(TaskCreationOptions.RunContinuationsAsynchronously);
        public Entry(GmOperation operation, string fingerprint, CancellationTokenSource cancel)
        { Operation = operation; Fingerprint = fingerprint; Cancel = cancel; }
    }
}
