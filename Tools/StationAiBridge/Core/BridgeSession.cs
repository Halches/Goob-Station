using System;
using System.Collections.Generic;

namespace Content.StationAiBridge;

/// <summary>Local control lease; deliberately contains no game/network-serializable types.</summary>
public sealed class BridgeSession
{
    private readonly Action _releaseInput;
    private readonly Dictionary<string, Outcome> _commands = new(StringComparer.Ordinal);
    private readonly List<string> _notes = new();
    private string? _world;
    private bool _eligible;
    private double _lastContact;

    public string Token { get; private set; } = Guid.NewGuid().ToString("N");
    public bool Running { get; private set; }
    public string Reason { get; private set; } = "Awaiting human handoff";
    public string? Actor { get; private set; }
    public IReadOnlyList<string> Notes => _notes;

    public BridgeSession(Action releaseInput) => _releaseInput = releaseInput;

    public bool SetContext(string world, string? actor, bool eligible)
    {
        var changed = _world != world;
        if (changed)
        {
            Pause("Server or round changed");
            Token = Guid.NewGuid().ToString("N");
            _world = world;
            _notes.Clear();
            _commands.Clear();
        }
        Actor = actor;
        _eligible = eligible && actor != null;
        if (!_eligible)
            Pause("Controlled station AI unavailable");
        return changed;
    }

    public void Start(double now)
    {
        if (!_eligible)
            throw new InvalidOperationException("Take an existing station AI role before handing over control.");
        if (!Running)
        {
            Token = Guid.NewGuid().ToString("N");
            _commands.Clear();
        }
        Running = true;
        Reason = "Human handed over control";
        Touch(now);
    }

    public void Pause(string reason)
    {
        if (Running)
        {
            Running = false;
            Token = Guid.NewGuid().ToString("N");
            _releaseInput();
        }
        Reason = reason;
    }

    public void Touch(double now) => _lastContact = now;

    public void CheckTimeout(double now)
    {
        if (Running && now - _lastContact >= 60)
            Pause("No agent contact for 60 seconds");
    }

    public object? Execute(string token, string commandId, double now, Func<object?> action)
    {
        CheckTimeout(now);
        if (!Running || token != Token)
            throw new InvalidOperationException("Control is paused or session is stale. Observe and explicitly start again.");
        if (string.IsNullOrWhiteSpace(commandId) || commandId.Length > 128)
            throw new ArgumentException("A non-empty commandId of at most 128 characters is required.");
        Touch(now);
        if (_commands.TryGetValue(commandId, out var cached))
        {
            if (cached.Error != null)
                throw new InvalidOperationException(cached.Error);
            return cached.Value;
        }
        if (_commands.Count >= 32768)
            throw new InvalidOperationException("Command history is full. Pause and start a new control session.");
        // Reserve before dispatch: an interrupted or failed dispatch must never be repeated blindly.
        _commands.Add(commandId, new Outcome(null, "Previous dispatch did not finish; observe its effect."));
        try
        {
            var value = action();
            _commands[commandId] = new Outcome(value, null);
            return value;
        }
        catch (Exception e)
        {
            _commands[commandId] = new Outcome(null, e.Message);
            throw;
        }
    }

    public void Remember(string note)
    {
        if (string.IsNullOrWhiteSpace(note) || note.Length > 4096)
            throw new ArgumentException("Note must contain 1–4096 characters.");
        if (_notes.Count == 128)
            _notes.RemoveAt(0);
        _notes.Add(note);
    }

    private sealed record Outcome(object? Value, string? Error);
}
