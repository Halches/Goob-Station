using Content.StationAiBridge;
using NUnit.Framework;

namespace StationAiBridge.Tests;

[TestFixture]
public sealed class InputLeaseTests
{
    [TestCase(-1)]
    [TestCase(1001)]
    public void InvalidDurationNeverPressesInput(int duration)
    {
        var presses = 0;
        var lease = new BridgeInputLease();
        Assert.That(() => lease.Begin("move", duration, 0, () => presses++, () => { }), Throws.ArgumentException);
        Assert.That(presses, Is.Zero);
    }

    [Test]
    public void RenewingHoldReleasesOldPressBeforeNewPress()
    {
        var events = new List<string>();
        var lease = new BridgeInputLease();
        lease.Begin("move", 500, 0, () => events.Add("down1"), () => events.Add("up1"));
        lease.Begin("move", 500, 0.2, () => events.Add("down2"), () => events.Add("up2"));
        lease.Tick(0.6);
        Assert.That(events, Is.EqualTo(new[] { "down1", "up1", "down2" }));
        lease.Tick(0.7);
        Assert.That(events.Last(), Is.EqualTo("up2"));
    }

    [Test]
    public void StopReleasesEveryInjectedHoldAndNoExpiredHoldRepeats()
    {
        var released = 0;
        var lease = new BridgeInputLease();
        lease.Begin("up", 1000, 0, () => { }, () => released++);
        lease.Begin("mouse", 1000, 0, () => { }, () => released++);
        lease.ReleaseAll();
        lease.Tick(5);
        Assert.That(released, Is.EqualTo(2));
    }
}
