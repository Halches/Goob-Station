using Robust.Client;

namespace Content.GmBridge;

internal static class GmClientProgram
{
    [STAThread]
    public static void Main(string[] args) => ContentStart.StartLibrary(args, new GameControllerOptions
    {
        ConfigFileName = "gm_client_config.toml",
        ContentBuildDirectory = "GmClient",
        DefaultWindowTitle = "Corvax Goob — GM client",
    });
}
