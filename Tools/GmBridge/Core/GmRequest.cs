using System;
using System.Linq;
using System.Text.Json;

namespace Content.GmBridge;

public readonly struct GmRequest
{
    public JsonElement Body { get; }
    public GmEffect Effect { get; }
    public GmRequest(JsonElement body) { Body = body; Effect = new GmEffect(); }
    public string Fingerprint => Body.GetRawText();
    public string[] Strings(string key) => Body.TryGetProperty(key, out var value) ? value.EnumerateArray().Select(x => x.GetString() ?? "").ToArray() : Array.Empty<string>();
    public bool Has(string key) => Body.TryGetProperty(key, out _);
    public string? String(string key) => Body.TryGetProperty(key, out var value) && value.ValueKind != JsonValueKind.Null ? value.GetString() : null;
    public string Required(string key) => String(key) is { Length: > 0 } value ? value : throw new ArgumentException($"'{key}' is required.");
    public int Int(string key, int fallback = 0) => Body.TryGetProperty(key, out var value) ? value.GetInt32() : fallback;
    public long Long(string key, long fallback = 0) => Body.TryGetProperty(key, out var value) ? value.GetInt64() : fallback;
    public float Number(string key, float fallback = 0) => Body.TryGetProperty(key, out var value) ? value.GetSingle() : fallback;
    public bool Bool(string key, bool fallback = false) => Body.TryGetProperty(key, out var value) ? value.GetBoolean() : fallback;
}

public sealed class GmEffect
{
    public bool Started { get; private set; }
    public void Mark() => Started = true;
}
