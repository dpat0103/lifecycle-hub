using System.Text.RegularExpressions;

namespace LifecycleHub.DownstreamApp.Scim;

/// <summary>
/// The SCIM filter subset this app supports: <c>userName eq "value"</c> and
/// <c>externalId eq "value"</c>. Anything else is reported as an invalid filter
/// rather than silently ignored, so a client never mistakes an unfiltered list
/// for a match.
/// </summary>
public sealed partial record ScimFilter(string Attribute, string Value)
{
    public const string UserName = "userName";
    public const string ExternalId = "externalId";

    public static bool TryParse(string text, out ScimFilter? filter)
    {
        var match = EqualityFilter().Match(text);
        if (!match.Success)
        {
            filter = null;
            return false;
        }

        var attribute = match.Groups["attribute"].Value.Equals(UserName, StringComparison.OrdinalIgnoreCase)
            ? UserName
            : ExternalId;
        var value = match.Groups["value"].Value.Replace("\\\"", "\"", StringComparison.Ordinal)
            .Replace("\\\\", "\\", StringComparison.Ordinal);
        filter = new ScimFilter(attribute, value);
        return true;
    }

    // [GeneratedRegex] builds the regex at compile time; "partial" lets the source
    // generator supply the method body.
    [GeneratedRegex("""^\s*(?<attribute>userName|externalId)\s+eq\s+"(?<value>(?:[^"\\]|\\.)*)"\s*$""", RegexOptions.IgnoreCase)]
    private static partial Regex EqualityFilter();
}
