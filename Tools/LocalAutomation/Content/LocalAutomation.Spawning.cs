#if !SS14_AUTOMATION_CLIENT
using System;
using Robust.Shared;
using Robust.Shared.GameObjects;
using Robust.Shared.LocalAutomation;
using Robust.Shared.Player;

namespace Content.Server.GameTicking;

// Local test setup is kept entirely in the API overlay. Original game C# stays untouched.
public sealed partial class GameTicker
{
    public bool LocalAutomationJoin(ICommonSession session)
    {
        var port = AutomationPipe.ConfiguredPort;
        if (port == 0 || _cfg.GetCVar(CVars.NetBindTo) != "127.0.0.1" || _cfg.GetCVar(CVars.NetPort) != port)
            throw new InvalidOperationException("Local test spawning is disabled.");
        if (session.AttachedEntity != null)
            return true;
        if (!_userDb.IsLoadComplete(session))
            return false;
        SpawnPlayer(session, GetPlayerProfile(session), EntityUid.Invalid, jobId: "Captain", lateJoin: false);
        return session.AttachedEntity != null;
    }
}
#endif
