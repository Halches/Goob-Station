using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading.Tasks;

namespace Content.GmBridge;

public sealed record GmFileDialog(string Id, string Kind, string? Filters, DateTimeOffset At);

public sealed class GmFileInbox
{
    private readonly object _gate = new();
    private readonly Dictionary<string, (GmFileDialog Dialog, TaskCompletionSource<string?> Reply)> _pending = new();

    public Task<string?> Request(string kind, string? filters)
    {
        if (kind is not ("open" or "save")) throw new ArgumentException("Use open or save.");
        var dialog = new GmFileDialog(Guid.NewGuid().ToString("N"), kind, filters, DateTimeOffset.UtcNow);
        var reply = new TaskCompletionSource<string?>(TaskCreationOptions.RunContinuationsAsynchronously);
        lock (_gate)
        {
            if (_pending.Count >= 32) throw new InvalidOperationException("Too many pending file dialogs.");
            _pending.Add(dialog.Id, (dialog, reply));
        }
        return reply.Task;
    }

    public GmFileDialog[] Pending()
    {
        lock (_gate) return _pending.Values.Select(x => x.Dialog).ToArray();
    }

    public void CancelAll()
    {
        lock (_gate)
        {
            foreach (var entry in _pending.Values) entry.Reply.TrySetResult(null);
            _pending.Clear();
        }
    }

    public void Respond(string id, string? path)
    {
        lock (_gate)
        {
            if (!_pending.TryGetValue(id, out var entry)) throw new ArgumentException("File dialog is stale or already answered.");
            if (path != null)
            {
                path = Path.GetFullPath(path);
                if (entry.Dialog.Kind == "open" && !File.Exists(path)) throw new FileNotFoundException("Selected file does not exist.", path);
                if (entry.Dialog.Kind == "save" && !Directory.Exists(Path.GetDirectoryName(path)))
                    throw new DirectoryNotFoundException("Destination directory does not exist.");
            }
            _pending.Remove(id);
            entry.Reply.TrySetResult(path);
        }
    }
}
