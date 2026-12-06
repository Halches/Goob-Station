using Content.StationAiBridge;
using NUnit.Framework;

namespace StationAiBridge.Tests;

[TestFixture]
public sealed class HandleTests
{
    [Test]
    public void OldSnapshotCannotClickAReplacementControl()
    {
        var handles = new BridgeHandles();
        var oldButton = new object();
        var first = handles.Begin(0);
        var id = handles.Add(oldButton, "Open door");
        handles.Begin(1);
        handles.Add(new object(), "Electrify door");
        Assert.That(() => handles.Resolve(first, id, 1, _ => "Open door", _ => true), Throws.InvalidOperationException);
    }

    [Test]
    public void ChangedLabelOrExpiredObservationRequiresRefresh()
    {
        var handles = new BridgeHandles();
        var snapshot = handles.Begin(10);
        var button = new object();
        var id = handles.Add(button, "Bolts up");
        Assert.That(handles.Resolve(snapshot, id, 11, _ => "Bolts up", _ => true), Is.SameAs(button));
        Assert.That(() => handles.Resolve(snapshot, id, 11, _ => "Bolts down", _ => true), Throws.InvalidOperationException);
        Assert.That(() => handles.Resolve(snapshot, id, 41, _ => "Bolts up", _ => true), Throws.InvalidOperationException);
        Assert.That(() => handles.Resolve(snapshot, id, 11, _ => "Bolts up", _ => false), Throws.InvalidOperationException);
    }

    [Test]
    public void OldHandleCannotBeCombinedWithANewSnapshot()
    {
        var handles = new BridgeHandles();
        handles.Begin(0);
        var oldId = handles.Add(new object(), "Close");
        var current = handles.Begin(1);
        handles.Add(new object(), "Close");
        Assert.That(() => handles.Resolve(current, oldId, 1, _ => "Close", _ => true), Throws.InvalidOperationException);
    }
}
