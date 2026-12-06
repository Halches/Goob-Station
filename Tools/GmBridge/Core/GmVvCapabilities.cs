using System;
using System.Collections.Generic;
using System.Linq;

namespace Content.GmBridge;

public static class GmVvCapabilities
{
    public static void Require(IEnumerable<string> advertised, string kind)
    {
        var required = kind switch
        {
            "members" => "Members",
            "components" or "validComponents" or "prototypes" => "Entity",
            "enumerable" => "Enumerable",
            _ => throw new ArgumentException("Unknown VV data kind."),
        };
        if (!advertised.Contains(required))
            throw new ArgumentException($"This remote object does not advertise the native {required} trait. Choose a supported selector/data kind.");
    }
}
