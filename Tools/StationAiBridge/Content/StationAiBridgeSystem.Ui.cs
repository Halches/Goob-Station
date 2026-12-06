using System;
using System.Collections.Generic;
using System.Linq;
using Content.Client.UserInterface.Controls;
using Robust.Client.UserInterface;
using Robust.Client.UserInterface.Controls;
using Robust.Shared.Utility;

namespace Content.StationAiBridge;

public sealed partial class StationAiBridgeSystem
{
    private static bool Excluded(Control control)
    {
        for (var current = control; current != null; current = current.Parent)
        {
            var type = current.GetType();
            var ns = type.Namespace ?? "";
            if (type.Name is "ChatBox" or "DebugConsole" or "ConsoleControl" ||
                ns.StartsWith("Content.Client.UserInterface.Systems.Chat", StringComparison.Ordinal) ||
                ns.StartsWith("Content.Client.Chat", StringComparison.Ordinal) ||
                ns.StartsWith("Content.Client.Administration", StringComparison.Ordinal) ||
                ns.StartsWith("Robust.Client.UserInterface.DevWindow", StringComparison.Ordinal) ||
                ns.Contains("ViewVariables", StringComparison.Ordinal)) return true;
        }
        return false;
    }

    private static string? TextOf(Control control) => control switch
    {
        Button button => button.Text,
        Label label => label.Text,
        RichTextLabel rich => rich.Text,
        LineEdit edit => edit.Text,
        TextEdit edit => Rope.Collapse(edit.TextRope),
        _ => null,
    };

    private static string Fingerprint(Control control) => $"{control.GetType().Name}/{control.Name}/{TextOf(control)}/{control.ToolTip}/{control is BaseButton { Disabled: true }}";

    private IEnumerable<Control> Controls(Control control)
    {
        if (!control.VisibleInTree || Excluded(control)) yield break;
        yield return control;
        foreach (var child in control.Children)
            foreach (var entry in Controls(child)) yield return entry;
    }

    private object[] ReadUi()
    {
        var controls = Controls(_ui.RootControl).Where(c => c.PixelWidth > 0 && c.PixelHeight > 0 &&
            (TextOf(c) != null || c.ToolTip != null || c is BaseButton || c.MouseFilter != Control.MouseFilterMode.Ignore))
            .Take(1800).ToArray();
        var ids = controls.ToDictionary(c => c, c => _handles.Add(c, Fingerprint(c)));
        return controls.Select(c => (object) new
        {
            id = ids[c], parent = Ancestors(c).Select(a => ids.GetValueOrDefault(a)).FirstOrDefault(id => id != null),
            type = c.GetType().Name, name = c.Name, styles = c.StyleClasses.ToArray(),
            window = Ancestors(c).OfType<FancyWindow>().FirstOrDefault()?.Title,
            text = TextOf(c), tooltip = c.ToolTip,
            x = c.GlobalPixelPosition.X, y = c.GlobalPixelPosition.Y, width = c.PixelWidth, height = c.PixelHeight,
            disabled = c is BaseButton { Disabled: true }, focused = _ui.KeyboardFocused == c,
            pressed = c is BaseButton button ? (bool?) button.Pressed : null,
            editable = c is LineEdit line ? (bool?) line.Editable : c is TextEdit text ? text.Editable : null,
        }).ToArray();
    }

    private static IEnumerable<Control> Ancestors(Control control)
    {
        for (var parent = control.Parent; parent != null; parent = parent.Parent) yield return parent;
    }

    private Control ResolveControl(BridgeRequest request) => (Control) _handles.Resolve(
        request.Required("snapshot"), request.Required("id"), Now,
        o => o is Control c ? Fingerprint(c) : "",
        o => o is Control c && c.VisibleInTree && !Excluded(c) && c.PixelWidth > 0 && c.PixelHeight > 0 &&
            c is not BaseButton { Disabled: true });
}
