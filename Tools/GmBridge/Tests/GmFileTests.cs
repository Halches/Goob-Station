using Content.GmBridge;
using NUnit.Framework;

namespace GmBridge.Tests;

[TestFixture]
public sealed class GmFileTests
{
    [Test]
    public async Task DisconnectCancelsAllPendingFileSelections()
    {
        var inbox = new GmFileInbox();
        var open = inbox.Request("open", null);
        var save = inbox.Request("save", null);
        inbox.CancelAll();
        Assert.That(await open, Is.Null);
        Assert.That(await save, Is.Null);
        Assert.That(inbox.Pending(), Is.Empty);
    }

    [Test]
    public async Task FileReplyResolvesOnlyTheSelectedPendingDialog()
    {
        var inbox = new GmFileInbox();
        var first = inbox.Request("open", "YAML");
        var second = inbox.Request("save", "YAML");
        var pending = inbox.Pending();
        var existing = Path.GetTempFileName();
        try
        {
            inbox.Respond(pending[0].Id, existing);
            Assert.That(await first, Is.EqualTo(Path.GetFullPath(existing)));
            Assert.That(second.IsCompleted, Is.False);
            Assert.That(() => inbox.Respond(pending[0].Id, existing), Throws.ArgumentException);
            inbox.CancelAll();
            Assert.That(await second, Is.Null);
        }
        finally { File.Delete(existing); }
    }

    [Test]
    public async Task MissingOpenFileDoesNotConsumeTheDialog()
    {
        var inbox = new GmFileInbox();
        var opening = inbox.Request("open", "YAML");
        var id = inbox.Pending().Single().Id;
        Assert.That(() => inbox.Respond(id, Path.Combine(Path.GetTempPath(), Guid.NewGuid() + ".yml")), Throws.TypeOf<FileNotFoundException>());
        Assert.That(opening.IsCompleted, Is.False);
        inbox.Respond(id, null);
        Assert.That(await opening, Is.Null);
    }
}
