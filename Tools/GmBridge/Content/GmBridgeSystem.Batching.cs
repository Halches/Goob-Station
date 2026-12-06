using System.Linq;
using System.Threading;
using System.Threading.Tasks;

namespace Content.GmBridge;

public sealed partial class GmBridgeSystem
{
    private void CheckBatchContext(string token, CancellationToken cancellation)
    {
        cancellation.ThrowIfCancellationRequested();
        SynchronizeContext();
        if (token != _session.Token || _session.Paused || !_session.Permitted || _channel == null)
            throw new InvalidOperationException("GM batch context changed, is disconnected or paused. Observe before issuing another request.");
    }

    private async Task<object?> VvReadMany(GmRequest request)
    {
        var paths = GmBatch.Paths(request);
        var side = GmBatch.Side(request);
        var token = request.String("session") ?? _session.Token;
        using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(20));
        var values = await GmBatch.Run(paths, path => side == "client"
                ? Task.FromResult(_variables.ReadPathSerialized(path)) : _variables.ReadRemotePath(path),
            () => { CheckBatchContext(token, timeout.Token); RequireCommand("vvread"); }, timeout.Token);
        return new { items = paths.Select((path, index) => new { path, value = values[index] }).ToArray() };
    }

    private async Task<object?> VvWriteMany(GmRequest request, CancellationToken cancellation)
    {
        var writes = GmBatch.Writes(request);
        var side = GmBatch.Side(request);
        var token = request.Required("session");
        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(cancellation);
        timeout.CancelAfter(TimeSpan.FromSeconds(20));
        await GmBatch.Run(writes, async item =>
        {
            request.Effect.Mark();
            if (side == "client") _variables.WritePath(item.Path, item.Value);
            else await _variables.WriteRemotePath(item.Path, item.Value);
            return true;
        }, () => { CheckBatchContext(token, timeout.Token); RequireCommand("vvwrite"); }, timeout.Token);
        return new { acknowledged = true, count = writes.Length };
    }
}
