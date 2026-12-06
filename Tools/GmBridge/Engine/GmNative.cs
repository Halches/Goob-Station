using System;
using System.IO;
using System.Linq;
using System.Numerics;
using System.Text.Json;
using System.Threading.Tasks;
using Robust.Client.Graphics;
using Robust.Client.Input;
using Robust.Client.UserInterface;
using Robust.Client.Upload;
using Robust.Shared;
using Robust.Shared.Configuration;
using Robust.Shared.IoC;
using Robust.Shared.Map;
using Robust.Shared.Utility;
using SixLabors.ImageSharp;

namespace Content.GmBridge
{
    public static class GmNative
    {
        public static GmFileInbox Files { get; } = new();
        public static string DataDirectory { get; } = Path.Combine(AppContext.BaseDirectory, "GmBridgeData", Environment.ProcessId.ToString());
        public static string? StorageFailure { get; private set; }

        public static Task<string?> PromptFile(bool save, FileDialogFilters? filters) => Files.Request(save ? "save" : "open",
            filters == null ? null : string.Join(";", filters.Groups.Select(g => string.Join(",", g.Extensions))));

        public static void Move(Vector2 position, int window = 1)
        {
            if (IoCManager.Resolve<IClydeInternal>() is not Robust.Client.Graphics.Clyde.Clyde clyde)
                throw new InvalidOperationException("Pointer input requires a graphical client.");
            clyde.MoveGmPointer(position, window);
        }

        public static void Scroll(Vector2 delta) => IoCManager.Resolve<IUserInterfaceManagerInternal>().MouseWheel(
            new MouseWheelEventArgs(delta, IoCManager.Resolve<IInputManager>().MouseScreenPosition));
        public static void Text(string text) => IoCManager.Resolve<IUserInterfaceManagerInternal>().TextEntered(new TextEnteredEventArgs(text));

        public static async Task<object?> Screenshot()
        {
            using var image = await IoCManager.Resolve<IClyde>().ScreenshotAsync(ScreenshotType.Final);
            Directory.CreateDirectory(DataDirectory);
            var path = Path.Combine(DataDirectory, $"screen-{DateTime.UtcNow:yyyyMMdd-HHmmss}-{Guid.NewGuid():N}.png");
            await Task.Run(() => image.SaveAsPng(path));
            return new { path, width = image.Width, height = image.Height, at = DateTimeOffset.UtcNow };
        }

        public static void Append(GmEvent entry)
        {
            try
            {
                Directory.CreateDirectory(DataDirectory);
                File.AppendAllText(Path.Combine(DataDirectory, "events.jsonl"), JsonSerializer.Serialize(entry, GmPipe.JsonOptions) + "\n");
            }
            catch (IOException e) { StorageFailure = e.Message; }
            catch (UnauthorizedAccessException e) { StorageFailure = e.Message; }
        }

        public static string ReadText(string path)
        {
            var info = new FileInfo(Path.GetFullPath(path));
            if (!info.Exists) throw new FileNotFoundException("Selected file does not exist.", info.FullName);
            if (info.Length > 16 * 1024 * 1024) throw new ArgumentException("Prototype text exceeds 16 MiB.");
            return File.ReadAllText(info.FullName);
        }

        public static void Deny(string message) => throw new UnauthorizedAccessException(message);

        public static object Upload(string path, string relative)
        {
            var config = IoCManager.Resolve<IConfigurationManager>();
            if (!config.GetCVar(CVars.ResourceUploadingEnabled)) throw new InvalidOperationException("Resource uploads are disabled by the server.");
            relative = relative.Replace('\\', '/');
            if (relative.StartsWith('/') || relative.Split('/').Any(s => s is ".." or ".") || string.IsNullOrWhiteSpace(relative))
                throw new ArgumentException("relative must be a non-empty virtual resource path without traversal.");
            path = Path.GetFullPath(path);
            var files = new System.Collections.Generic.List<(ResPath Relative, byte[] Data)>();
            var paths = Directory.Exists(path)
                ? Directory.EnumerateFiles(path, "*", new EnumerationOptions { RecurseSubdirectories = true, AttributesToSkip = FileAttributes.ReparsePoint })
                : File.Exists(path) ? new[] { path } : throw new FileNotFoundException("Upload source is missing.", path);
            foreach (var source in paths)
            {
                var info = new FileInfo(source);
                var limit = config.GetCVar(CVars.ResourceUploadingLimitMb);
                if (limit > 0 && info.Length / (1024d * 1024d) > limit) throw new ArgumentException($"File exceeds the native upload limit: {info.Name}");
                var destination = Directory.Exists(path) ? new ResPath(relative) / new ResPath(Path.GetRelativePath(path, source).Replace('\\', '/')) : new ResPath(relative);
                files.Add((destination, File.ReadAllBytes(source)));
            }
            if (files.Count == 0) throw new ArgumentException("Upload source contains no files.");
            IoCManager.Resolve<NetworkResourceManager>().UploadResources(files);
            return new { dispatched = true, files = files.Count, bytes = files.Sum(f => (long)f.Data.Length), relative,
                verify = "Native resource transfer was started; verify resource use/server state separately." };
        }
    }
}

namespace Robust.Client.Graphics.Clyde
{
    internal sealed partial class Clyde
    {
        internal void MoveGmPointer(Vector2 position, int windowId)
        {
            var window = _windows.FirstOrDefault(w => w.Id == new WindowId(windowId)) ?? throw new InvalidOperationException("Game window is unavailable.");
            var relative = position - window.LastMousePos;
            window.LastMousePos = position;
            _currentHoveredWindow = window;
            IoCManager.Resolve<IUserInterfaceManagerInternal>().MouseMove(new MouseMoveEventArgs(relative, new ScreenCoordinates(position, window.Id)));
        }
    }
}
