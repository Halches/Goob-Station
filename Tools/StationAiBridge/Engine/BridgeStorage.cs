using System;
using System.IO;
using System.Text.Json;
using System.Threading.Tasks;
using Robust.Client.Graphics;
using Robust.Shared.IoC;
using SixLabors.ImageSharp;

namespace Content.StationAiBridge;

public sealed class BridgeStorage
{
    public string DirectoryPath { get; private set; } = "";
    public string? Failure { get; private set; }

    public void BeginRound()
    {
        DirectoryPath = Path.Combine(AppContext.BaseDirectory, "StationAiBridgeData",
            $"{DateTime.UtcNow:yyyyMMdd-HHmmss}-{Guid.NewGuid():N}");
        try { Directory.CreateDirectory(DirectoryPath); }
        catch (IOException e) { Failure = e.Message; }
        catch (UnauthorizedAccessException e) { Failure = e.Message; }
    }

    public void Append(BridgeEvent entry)
    {
        try
        {
            File.AppendAllText(Path.Combine(DirectoryPath, "events.jsonl"),
                JsonSerializer.Serialize(entry, BridgePipe.JsonOptions) + "\n");
        }
        catch (IOException e) { Failure = e.Message; }
        catch (UnauthorizedAccessException e) { Failure = e.Message; }
    }

    public async Task<object?> Screenshot()
    {
        using var image = await IoCManager.Resolve<IClyde>().ScreenshotAsync(ScreenshotType.Final);
        var filename = Path.Combine(DirectoryPath, $"screen-{Guid.NewGuid():N}.png");
        await Task.Run(() => image.SaveAsPng(filename));
        return new { path = filename, at = DateTimeOffset.UtcNow, width = image.Width, height = image.Height };
    }
}
