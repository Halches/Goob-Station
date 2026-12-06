using System;
using Robust.Client;
using Robust.Shared.Console;
using Robust.Shared.IoC;
using Robust.Shared.Network;
using Robust.Shared.Utility;
using Robust.Shared.Asynchronous;

namespace Content.GmBridge;

/// <summary>Native launcher authentication runs before the first network connection.</summary>
public sealed class GmConnectCommand : IConsoleCommand
{
    public string Command => "gmconnect";
    public string Description => "Authenticate an existing launcher account, then connect with the GM client.";
    public string Help => "gmconnect <launcher-account-name> <host:port> [public-key|-]";
    public static string? Failure { get; private set; }
    public static string? Account { get; private set; }

    public void Execute(IConsoleShell shell, string argStr, string[] args)
    {
        if (!GmHost.Enabled) { shell.WriteError("GM bridge is not enabled."); return; }
        GmHost.GetOrCreate(IoCManager.Resolve<ITaskManager>());
        if (args.Length is not (2 or 3)) { shell.WriteError(Help); return; }
        var account = args[0];
        var server = args[1];
        var auth = IoCManager.Resolve<IAuthManager>();
        auth.Token = null;
        auth.UserId = null;
        auth.PubKey = args.Length == 3 && args[2] != "-" ? args[2] : null;
        if (account != "-")
        {
            shell.ExecuteCommand("launchauth " + CommandParsing.Escape(account));
            if (auth.UserId == null || string.IsNullOrEmpty(auth.Token))
            {
                Failure = "The selected launcher login is missing or expired. Sign in through the normal SS14 launcher first.";
                shell.WriteError(Failure);
                return;
            }
        }
        Failure = null;
        Account = account;
        var client = IoCManager.Resolve<IBaseClient>();
        var address = new Uri(server.Contains("://", StringComparison.Ordinal) ? server : "ss14://" + server);
        client.ConnectToServer(address.Host, address.Port > 0 ? checked((ushort)address.Port) : client.DefaultPort);
    }
}
