using Content.StationAiBridge;
using NUnit.Framework;

namespace StationAiBridge.Tests;

[TestFixture]
public sealed class SessionTests
{
    [Test]
    public void StopInvalidatesCommandsAndReleasesInput()
    {
        var released = 0;
        var session = new BridgeSession(() => released++);
        session.SetContext("server/round1", "ai", true);
        session.Start(0);
        var token = session.Token;
        session.Execute(token, "one", 1, () => "sent");
        session.Pause("human stop");
        Assert.That(released, Is.EqualTo(1));
        Assert.That(() => session.Execute(token, "two", 2, () => "bad"), Throws.InvalidOperationException);
    }

    [Test]
    public void RepeatedCommandDoesNotRepeatEffect()
    {
        var calls = 0;
        var session = new BridgeSession(() => { });
        session.SetContext("round", "ai", true);
        session.Start(0);
        var result = session.Execute(session.Token, "open", 1, () => ++calls);
        var repeated = session.Execute(session.Token, "open", 2, () => ++calls);
        Assert.That(repeated, Is.EqualTo(result));
        Assert.That(calls, Is.EqualTo(1));
    }

    [Test]
    public void RoundChangeClearsMemoryAndRequiresNewStart()
    {
        var session = new BridgeSession(() => { });
        session.SetContext("round1", "ai", true);
        session.Start(0);
        session.Remember("crew request");
        session.SetContext("round2", "ai", true);
        Assert.That(session.Running, Is.False);
        Assert.That(session.Notes, Is.Empty);
    }

    [Test]
    public void ExpectedRemoteControlTransitionKeepsMemory()
    {
        var session = new BridgeSession(() => { });
        session.SetContext("round", "ai", true);
        session.Start(0);
        session.Remember("repair medbay");
        session.SetContext("round", "borg", true);
        Assert.That(session.Running, Is.True);
        Assert.That(session.Notes, Has.Count.EqualTo(1));
    }

    [Test]
    public void WatchdogPausesAndReleasesInputAfterSixtySeconds()
    {
        var released = 0;
        var session = new BridgeSession(() => released++);
        session.SetContext("round", "ai", true);
        session.Start(10);
        session.CheckTimeout(69.9);
        Assert.That(session.Running, Is.True);
        session.CheckTimeout(70);
        Assert.That(session.Running, Is.False);
        Assert.That(released, Is.EqualTo(1));
    }

    [Test]
    public void RoleLossRevokesControl()
    {
        var session = new BridgeSession(() => { });
        session.SetContext("round", "ai", true);
        session.Start(0);
        session.SetContext("round", "ghost", false);
        Assert.That(session.Running, Is.False);
        Assert.That(() => session.Start(1), Throws.InvalidOperationException);
    }

    [Test]
    public void JournalReportsLostEventsAndKeepsSequenceAcrossClear()
    {
        var journal = new BridgeJournal(2);
        journal.Add("chat", "one");
        journal.Add("chat", "two");
        journal.Add("chat", "three");
        Assert.That(journal.Read(0).ResyncRequired, Is.True);
        var delta = journal.Read(1);
        Assert.That(delta.ResyncRequired, Is.False);
        Assert.That(delta.Events.Select(e => e.Id), Is.EqualTo(new long[] { 2, 3 }));
        journal.Clear();
        journal.Add("round", "next");
        Assert.That(journal.Read(3).Events.Single().Id, Is.EqualTo(4));
    }
}
