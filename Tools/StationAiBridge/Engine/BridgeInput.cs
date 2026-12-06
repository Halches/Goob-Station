using System;
using System.Numerics;
using Robust.Client.Input;
using Robust.Client.UserInterface;
using Robust.Shared.IoC;
using Robust.Shared.Map;

namespace Robust.Client.Graphics.Clyde;

public static class StationAiBridgeInput
{
    public static void Move(Vector2 position)
    {
        if (IoCManager.Resolve<IClydeInternal>() is not Clyde clyde)
            throw new InvalidOperationException("A graphical client is required.");
        clyde.MoveStationAiPointer(position);
    }

    public static void Scroll(Vector2 delta) => IoCManager.Resolve<IUserInterfaceManagerInternal>()
        .MouseWheel(new MouseWheelEventArgs(delta, IoCManager.Resolve<IInputManager>().MouseScreenPosition));

    public static void Text(string text) => IoCManager.Resolve<IUserInterfaceManagerInternal>()
        .TextEntered(new TextEnteredEventArgs(text));
}

internal sealed partial class Clyde
{
    internal void MoveStationAiPointer(Vector2 position)
    {
        var window = _mainWindow ?? throw new InvalidOperationException("Game window is unavailable.");
        var relative = position - window.LastMousePos;
        window.LastMousePos = position;
        _currentHoveredWindow = window;
        IoCManager.Resolve<IUserInterfaceManagerInternal>().MouseMove(
            new MouseMoveEventArgs(relative, new ScreenCoordinates(position, window.Id)));
    }
}
