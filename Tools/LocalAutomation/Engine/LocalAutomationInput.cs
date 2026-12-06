using System;
using System.Numerics;
using Robust.Client.Input;
using Robust.Client.UserInterface;
using Robust.Shared.IoC;
using Robust.Shared.Map;

namespace Robust.Client.Graphics.Clyde;

/// <summary>Feeds the normal client input pipeline without moving the operating system pointer.</summary>
public static class LocalAutomationInput
{
    public static void Move(Vector2 position)
    {
        if (IoCManager.Resolve<IClydeInternal>() is not Clyde clyde)
            throw new InvalidOperationException("Pointer input requires a graphical client.");

        clyde.MoveAutomationPointer(position);
    }

    public static void Scroll(Vector2 delta)
    {
        var position = IoCManager.Resolve<IInputManager>().MouseScreenPosition;
        IoCManager.Resolve<IUserInterfaceManagerInternal>().MouseWheel(new MouseWheelEventArgs(delta, position));
    }

    public static void Text(string text)
    {
        IoCManager.Resolve<IUserInterfaceManagerInternal>().TextEntered(new TextEnteredEventArgs(text));
    }
}

internal sealed partial class Clyde
{
    internal void MoveAutomationPointer(Vector2 position)
    {
        var window = _mainWindow ?? throw new InvalidOperationException("The game window is unavailable.");
        var relative = position - window.LastMousePos;
        window.LastMousePos = position;
        _currentHoveredWindow = window;
        var args = new MouseMoveEventArgs(relative, new ScreenCoordinates(position, window.Id));
        IoCManager.Resolve<IUserInterfaceManagerInternal>().MouseMove(args);
    }
}
