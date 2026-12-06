using Content.GmBridge;
using NUnit.Framework;

namespace GmBridge.Tests;

[TestFixture]
public sealed class GmVvCapabilityTests
{
    [Test]
    public void UnsupportedNativeTraitIsRejectedBeforeSendingADataRequest()
    {
        Assert.That(() => GmVvCapabilities.Require(Array.Empty<string>(), "members"), Throws.ArgumentException);
        Assert.That(() => GmVvCapabilities.Require(new[] { "Members" }, "components"), Throws.ArgumentException);
        Assert.That(() => GmVvCapabilities.Require(new[] { "Entity" }, "enumerable"), Throws.ArgumentException);
        Assert.That(() => GmVvCapabilities.Require(new[] { "Members" }, "members"), Throws.Nothing);
        Assert.That(() => GmVvCapabilities.Require(new[] { "Entity" }, "components"), Throws.Nothing);
        Assert.That(() => GmVvCapabilities.Require(new[] { "Enumerable" }, "enumerable"), Throws.Nothing);
    }
}
