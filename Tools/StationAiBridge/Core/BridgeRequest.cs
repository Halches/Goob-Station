using System;
using System.Text.Json;

namespace Content.StationAiBridge;

/// <summary>Sandbox-safe access to the client-only JSON request.</summary>
public readonly struct BridgeRequest
{
    private readonly JsonElement _value;
    public BridgeRequest(JsonElement value) => _value = value;
    public bool Has(string key) => _value.TryGetProperty(key, out _);
    public string? String(string key) => _value.TryGetProperty(key, out var value) ? value.GetString() : null;
    public string Required(string key) => String(key) is { Length: > 0 } text ? text : throw new ArgumentException($"'{key}' is required.");
    public int Int(string key, int fallback = 0) => _value.TryGetProperty(key, out var value) ? value.GetInt32() : fallback;
    public long Long(string key, long fallback = 0) => _value.TryGetProperty(key, out var value) ? value.GetInt64() : fallback;
    public float Number(string key, float fallback = 0) => _value.TryGetProperty(key, out var value) ? value.GetSingle() : fallback;
}
