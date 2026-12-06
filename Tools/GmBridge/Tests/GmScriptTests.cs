using System.Diagnostics;
using System.Text.Json;
using Content.GmBridge;
using NUnit.Framework;

namespace GmBridge.Tests;

[TestFixture]
public sealed class GmScriptTests
{
    [TestCase(true)]
    [TestCase(false)]
    public async Task MutationRequiresObservedSessionAndKeepsTimedOutReceipt(bool includeSession)
    {
        var root = new DirectoryInfo(AppContext.BaseDirectory);
        while (root != null && !File.Exists(Path.Combine(root.FullName, "Tools/GmBridge/Invoke-Gm.ps1"))) root = root.Parent;
        Assert.That(root, Is.Not.Null);
        var operation = "timeout-" + Guid.NewGuid().ToString("N");
        var effects = 0;
        using var server = new GmPipe("SS14.Gm." + Environment.ProcessId, async (_, ct) =>
        {
            Interlocked.Increment(ref effects);
            await Task.Delay(1200, ct);
            return new { id = operation, status = "dispatched" };
        });
        var requestFile = Path.Combine(Path.GetTempPath(), "gm request " + Guid.NewGuid().ToString("N") + ".json");
        var request = new Dictionary<string, object> { ["op"] = "console", ["operationId"] = operation, ["command"] = "echo test" };
        if (includeSession) request["session"] = "test";
        await File.WriteAllTextAsync(requestFile, JsonSerializer.Serialize(request));
        try
        {
            var executable = "pwsh";
            var start = new ProcessStartInfo(executable) { UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true };
            foreach (var arg in new[] { "-NoProfile", "-File", Path.Combine(root!.FullName, "Tools/GmBridge/Invoke-Gm.ps1"), "-ProcessId", Environment.ProcessId.ToString(), "-RequestFile", requestFile, "-TimeoutMs", "200" }) start.ArgumentList.Add(arg);
            using var process = Process.Start(start)!;
            var output = process.StandardOutput.ReadToEndAsync();
            var error = process.StandardError.ReadToEndAsync();
            await process.WaitForExitAsync().WaitAsync(TimeSpan.FromSeconds(15));
            await output;
            var message = await error;
            Assert.That(process.ExitCode, Is.Not.Zero);
            if (includeSession)
            {
                Assert.That(message, Does.Contain(operation), "An uncertain mutation must remain queryable by its ID.");
                Assert.That(effects, Is.EqualTo(1));
            }
            else
            {
                Assert.That(message, Does.Contain("Explicit session"));
                Assert.That(effects, Is.Zero, "The wrapper must not silently refresh a target's old context.");
            }
        }
        finally { File.Delete(requestFile); }
    }
}
