using Content.GmBridge;
using NUnit.Framework;

namespace GmBridge.Tests;

[TestFixture]
public sealed class GmSessionTests
{
    [Test]
    public async Task NativePermittedNonAdminCommandDoesNotBypassPauseOrStaleToken()
    {
        using var session = new GmSession(() => { });
        session.SetContext("deadmin", false);
        var token = session.Token;
        Assert.That(() => session.ExecuteAsync(token, "blocked", "privileged", _ => Task.FromResult<object?>(null)), Throws.InvalidOperationException);
        var permitted = await session.ExecuteAsync(token, "readmin", "native-permitted", _ => Task.FromResult<object?>(null), allowUnprivileged: true);
        Assert.That(permitted.Status, Is.EqualTo("dispatched"));
        session.Pause();
        Assert.That(() => session.ExecuteAsync(session.Token, "paused", "native-permitted", _ => Task.FromResult<object?>(null), allowUnprivileged: true), Throws.InvalidOperationException);
        session.Resume();
        Assert.That(() => session.ExecuteAsync(token, "stale", "native-permitted", _ => Task.FromResult<object?>(null), allowUnprivileged: true), Throws.InvalidOperationException);
    }

    [Test]
    public async Task ErrorAfterEffectIsUnknownAndDoesNotBlockNextOperation()
    {
        using var session = new GmSession(() => { });
        session.SetContext("connected", true);
        var sent = false;
        var receipt = await session.ExecuteAsync(session.Token, "sent", "write", _ =>
        {
            sent = true;
            throw new TimeoutException("No server response after sending.");
        }, () => sent);
        Assert.That(receipt.Status, Is.EqualTo("unknown"));
        Assert.That((await session.ExecuteAsync(session.Token, "next", "other", _ => Task.FromResult<object?>(1))).Status, Is.EqualTo("dispatched"));
    }

    [Test]
    public async Task EverySessionRotationInvalidatesUiHandlesAndPreservesReceipts()
    {
        using var session = new GmSession(() => { });
        var handles = new GmHandles();
        session.Invalidated += handles.Clear;
        session.SetContext("connected", true);
        await session.ExecuteAsync(session.Token, "kept", "command", _ => Task.FromResult<object?>(null));
        foreach (var transition in new Action[] { session.Pause, session.Resume, () => session.SetContext("disconnected", false), () => session.SetContext("reconnected", true) })
        {
            var snapshot = handles.Begin(1);
            var id = handles.Add(new object(), "button");
            transition();
            Assert.That(() => handles.Resolve(snapshot, id, 2, _ => "button", _ => true), Throws.InvalidOperationException);
            Assert.That(session.Get("kept").Status, Is.EqualTo("dispatched"));
        }
        session.Pause();
        session.SetContext("disconnect again", false);
        session.SetContext("connect again", true);
        Assert.That(session.Paused, Is.True);
    }

    [Test]
    public async Task ConcurrentDuplicateRequestsDispatchOnlyOnce()
    {
        using var session = new GmSession(() => { });
        session.SetContext("server/round/rights", true);
        var gate = new TaskCompletionSource<object?>();
        var calls = 0;
        var completed = new TaskCompletionSource<GmOperation>();
        var notifications = 0;
        session.Completed += operation => { notifications++; completed.TrySetResult(operation); };
        var first = session.ExecuteAsync(session.Token, "spawn-1", "spawn human", _ => { calls++; return gate.Task; });
        var second = session.ExecuteAsync(session.Token, "spawn-1", "spawn human", _ => { calls++; return gate.Task; });
        gate.SetResult(new { entity = "74" });
        Assert.That((await first).Id, Is.EqualTo((await second).Id));
        Assert.That(calls, Is.EqualTo(1));
        Assert.That(session.Get("spawn-1").Status, Is.EqualTo("dispatched"));
        await completed.Task;
        Assert.That(notifications, Is.EqualTo(1));
    }

    [Test]
    public async Task ReusingOperationIdForDifferentActionIsRejected()
    {
        using var session = new GmSession(() => { });
        session.SetContext("round", true);
        await session.ExecuteAsync(session.Token, "one", "original", _ => Task.FromResult<object?>(1));
        Assert.That(() => session.ExecuteAsync(session.Token, "one", "different", _ => Task.FromResult<object?>(2)), Throws.ArgumentException);
    }

    [Test]
    public async Task ContextChangeCancelsOldWaitAndPreventsQueuedEffect()
    {
        using var session = new GmSession(() => { });
        session.SetContext("round-1", true);
        var oldToken = session.Token;
        var entered = new TaskCompletionSource();
        var first = session.ExecuteAsync(oldToken, "first", "wait", async ct => { entered.SetResult(); await Task.Delay(Timeout.Infinite, ct); return null; });
        await entered.Task;
        var queuedEffects = 0;
        var queued = session.ExecuteAsync(oldToken, "queued", "spawn", _ => Task.FromResult<object?>(++queuedEffects));
        session.SetContext("round-2", true);
        Assert.That((await first).Status, Is.EqualTo("unknown"));
        Assert.That((await queued).Status, Is.EqualTo("cancelled"));
        Assert.That(queuedEffects, Is.Zero);
        Assert.That(() => session.ExecuteAsync(oldToken, "stale", "write", _ => Task.FromResult<object?>(0)), Throws.InvalidOperationException);
    }

    [Test]
    public async Task PauseReleasesInputAndRequiresFreshSessionOnResume()
    {
        var releases = 0;
        using var session = new GmSession(() => releases++);
        session.SetContext("round", true);
        var previous = session.Token;
        var beforePause = releases;
        session.Pause();
        Assert.That(releases - beforePause, Is.EqualTo(1));
        Assert.That(() => session.ExecuteAsync(previous, "one", "click", _ => Task.FromResult<object?>(0)), Throws.InvalidOperationException);
        session.Resume();
        Assert.That(session.Token, Is.Not.EqualTo(previous));
        Assert.That((await session.ExecuteAsync(session.Token, "two", "click", _ => Task.FromResult<object?>(0))).Status, Is.EqualTo("dispatched"));
    }

    [Test]
    public async Task PermissionLossInvalidatesExistingSession()
    {
        using var session = new GmSession(() => { });
        session.SetContext("round", true);
        var previous = session.Token;
        session.SetContext("round", false);
        Assert.That(() => session.ExecuteAsync(previous, "one", "write", _ => Task.FromResult<object?>(0)), Throws.InvalidOperationException);
        session.SetContext("round", true);
        var outcome = await session.ExecuteAsync(session.Token, "denied", "server denial", _ => throw new UnauthorizedAccessException("Denied by server"));
        Assert.That(outcome.Status, Is.EqualTo("denied"));
    }

    [Test]
    public async Task NativeAcknowledgementDoesNotInventVerifiedSuccess()
    {
        using var session = new GmSession(() => { });
        session.SetContext("round", true);
        var sent = await session.ExecuteAsync(session.Token, "sent", "console", _ => Task.FromResult<object?>(new { accepted = true }));
        Assert.That(sent.Status, Is.EqualTo("dispatched"));
        var verified = await session.ExecuteAsync(session.Token, "readback", "vv", _ => Task.FromResult<object?>(new GmOutcome("verified", 12, new { observed = 12 })));
        Assert.That(verified.Status, Is.EqualTo("verified"));
        Assert.That(verified.Evidence, Is.Not.Null);
    }

    [Test]
    public void JournalReportsMissingEventsAndDoesNotReuseSequence()
    {
        var journal = new GmJournal(2);
        journal.Add("console", "one");
        journal.Add("console", "two");
        journal.Add("console", "three");
        Assert.That(journal.Read(0).ResyncRequired, Is.True);
        Assert.That(journal.Read(1).Events.Select(x => x.Id), Is.EqualTo(new long[] { 2, 3 }));
        journal.Clear();
        Assert.That(journal.Add("context", "next").Id, Is.EqualTo(4));
    }
}
