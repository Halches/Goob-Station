using Content.GmBridge;
using NUnit.Framework;

namespace GmBridge.Tests;

[TestFixture]
public sealed class GmSessionControlTests
{
    [Test]
    public async Task ContextRotationCancelsQueuedOperationBeforeCancellationCallbacksReachIt()
    {
        using var session = new GmSession(() => { });
        session.SetContext("first", true);
        var observed = session.Token;
        var finishActive = new TaskCompletionSource<object?>(TaskCreationOptions.RunContinuationsAsynchronously);
        var active = session.ExecuteAsync(observed, "active", "wait", _ => finishActive.Task);
        var effects = 0;
        var queued = session.ExecuteAsync(observed, "queued", "effect", _ => Task.FromResult<object?>(++effects));

        // Hold the existing gap between rotating the context and canceling its linked operations.
        // Registering last makes this callback run before those links; production needs no test hook.
        var context = (CancellationTokenSource)typeof(GmSession)
            .GetField("_context", System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic)!
            .GetValue(session)!;
        using var cancellationEntered = new ManualResetEventSlim();
        using var releaseCancellation = new ManualResetEventSlim();
        using var registration = context.Token.Register(() =>
        {
            cancellationEntered.Set();
            releaseCancellation.Wait(TimeSpan.FromSeconds(10));
        });
        var transition = Task.Run(() => session.SetContext("replacement", true));
        try
        {
            Assert.That(await Task.Run(() => cancellationEntered.Wait(TimeSpan.FromSeconds(5))), Is.True);
            finishActive.SetResult(null);
            var receipt = await queued.WaitAsync(TimeSpan.FromSeconds(5));
            Assert.That(effects, Is.Zero);
            Assert.That(receipt.Status, Is.EqualTo("cancelled"));
        }
        finally
        {
            releaseCancellation.Set();
            finishActive.TrySetResult(null);
            await transition.WaitAsync(TimeSpan.FromSeconds(5));
            await active.WaitAsync(TimeSpan.FromSeconds(5));
        }
    }

    [Test]
    public void StalePauseCannotPauseTheReplacementContextOrReleaseItsInput()
    {
        var releases = 0;
        using var session = new GmSession(() => releases++);
        session.SetContext("first", true);
        var observed = session.Token;
        session.SetContext("replacement", true);
        var current = session.Token;
        var releasesBefore = releases;
        var invalidations = 0;
        session.Invalidated += () => invalidations++;

        Assert.That(() => session.Pause(observed), Throws.InvalidOperationException);
        Assert.That(session.Paused, Is.False);
        Assert.That(session.Token, Is.EqualTo(current));
        Assert.That(releases, Is.EqualTo(releasesBefore));
        Assert.That(invalidations, Is.Zero);
    }

    [Test]
    public void StaleResumeCannotResumeTheReplacementPausedContext()
    {
        using var session = new GmSession(() => { });
        session.SetContext("first", true);
        session.Pause();
        var observed = session.Token;
        session.SetContext("replacement", false);
        var current = session.Token;
        var invalidations = 0;
        session.Invalidated += () => invalidations++;

        Assert.That(() => session.Resume(observed), Throws.InvalidOperationException);
        Assert.That(session.Paused, Is.True);
        Assert.That(session.Token, Is.EqualTo(current));
        Assert.That(invalidations, Is.Zero);
    }

    [Test]
    public async Task StaleCancelCannotCancelAnOperationInTheReplacementContext()
    {
        using var session = new GmSession(() => { });
        session.SetContext("first", true);
        var observed = session.Token;
        session.SetContext("replacement", true);
        var operation = session.ExecuteAsync(session.Token, "replacement-operation", "wait", async cancellation =>
        {
            await Task.Delay(Timeout.Infinite, cancellation);
            return null;
        });
        Assert.That(session.Get("replacement-operation").Status, Is.EqualTo("running"));
        try
        {
            Assert.That(() => session.Cancel("replacement-operation", observed), Throws.InvalidOperationException);
            Assert.That(session.Get("replacement-operation").Status, Is.EqualTo("running"));
            Assert.That(operation.IsCompleted, Is.False);
        }
        finally { session.Cancel("replacement-operation"); }
        Assert.That((await operation.WaitAsync(TimeSpan.FromSeconds(5))).Status, Is.EqualTo("unknown"));
    }

    [Test]
    public void MatchingControlSessionCanPauseAndResumeWithoutAdminPermissions()
    {
        var releases = 0;
        using var session = new GmSession(() => releases++);
        session.SetContext("disconnected", false);
        var beforePause = releases;
        var observed = session.Token;

        session.Pause(observed);
        Assert.That(session.Paused, Is.True);
        Assert.That(session.Token, Is.Not.EqualTo(observed));
        Assert.That(releases, Is.EqualTo(beforePause + 1));
        observed = session.Token;
        session.Resume(observed);
        Assert.That(session.Paused, Is.False);
        Assert.That(session.Token, Is.Not.EqualTo(observed));
        Assert.That(session.Permitted, Is.False);
    }

    [Test]
    public async Task MatchingControlSessionCancelsTheSelectedOperation()
    {
        using var session = new GmSession(() => { });
        session.SetContext("connected", true);
        var observed = session.Token;
        var operation = session.ExecuteAsync(observed, "cancel-me", "wait", async cancellation =>
        {
            await Task.Delay(Timeout.Infinite, cancellation);
            return null;
        });

        session.Cancel("cancel-me", observed);
        Assert.That((await operation.WaitAsync(TimeSpan.FromSeconds(5))).Status, Is.EqualTo("unknown"));
        Assert.That(session.Token, Is.EqualTo(observed));
    }

    [Test]
    public void MissingControlSessionKeepsLegacyPauseAndResumeBehavior()
    {
        using var session = new GmSession(() => { });
        session.SetContext("connected", true);
        session.Pause(null);
        Assert.That(session.Paused, Is.True);
        session.Resume(null);
        Assert.That(session.Paused, Is.False);
    }
}
