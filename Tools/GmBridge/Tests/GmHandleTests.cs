using Content.GmBridge;
using NUnit.Framework;

namespace GmBridge.Tests;

[TestFixture]
public sealed class GmHandleTests
{
    [Test]
    public void SnapshotRejectsReplacedExpiredAndChangedTargets()
    {
        var handles = new GmHandles();
        var original = new object();
        var snapshot = handles.Begin(10);
        var id = handles.Add(original, "button enabled");
        Assert.That(handles.Resolve(snapshot, id, 11, _ => "button enabled", _ => true), Is.SameAs(original));
        Assert.That(() => handles.Resolve(snapshot, id, 11, _ => "button disabled", _ => true), Throws.InvalidOperationException);
        Assert.That(() => handles.Resolve(snapshot, id, 41, _ => "button enabled", _ => true), Throws.InvalidOperationException);
        handles.Begin(42);
        Assert.That(() => handles.Resolve(snapshot, id, 43, _ => "button enabled", _ => true), Throws.InvalidOperationException);
    }
}
