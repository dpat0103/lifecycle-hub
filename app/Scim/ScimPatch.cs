using System.Text.Json;
using System.Text.RegularExpressions;
using LifecycleHub.DownstreamApp.Data;

namespace LifecycleHub.DownstreamApp.Scim;

/// <summary>A PATCH request that cannot be applied, with the SCIM error type to report.</summary>
public sealed record ScimPatchError(string Detail, string ScimType);

/// <summary>
/// Applies SCIM PATCH operations (RFC 7644 Section 3.5.2) to a user in memory.
///
/// Supported paths: <c>active</c>, <c>roles</c>, <c>roles[value eq "x"]</c> (remove),
/// <c>displayName</c>, <c>name.givenName</c>, <c>name.familyName</c> and <c>externalId</c>.
/// An operation without a path takes an object of those attributes, which is the
/// form Microsoft Entra ID sends, for example <c>{"active": "False"}</c>.
///
/// The request is all or nothing: the caller saves only when no error is returned,
/// and the request-scoped DbContext discards any partial change otherwise.
/// </summary>
public static partial class ScimPatch
{
    public static ScimPatchError? Apply(AppUser user, IReadOnlyList<ScimPatchOperation>? operations, DateTime now)
    {
        if (operations is null || operations.Count == 0)
        {
            return new ScimPatchError("The request has no Operations.", "invalidSyntax");
        }

        try
        {
            foreach (var operation in operations)
            {
                ApplyOne(user, operation, now);
            }
        }
        catch (PatchException error)
        {
            return error.Error;
        }

        user.UpdatedAt = now;
        return null;
    }

    private static void ApplyOne(AppUser user, ScimPatchOperation operation, DateTime now)
    {
        var op = operation.Op?.Trim().ToLowerInvariant();
        if (op is not ("add" or "remove" or "replace"))
        {
            throw Invalid($"Unsupported op '{operation.Op}'. Use add, remove or replace.", "invalidSyntax");
        }

        if (string.IsNullOrWhiteSpace(operation.Path))
        {
            if (op == "remove")
            {
                throw Invalid("A remove operation needs a path.", "noTarget");
            }
            if (operation.Value is not { ValueKind: JsonValueKind.Object } attributes)
            {
                throw Invalid("An operation without a path needs an object value.", "invalidValue");
            }
            foreach (var attribute in attributes.EnumerateObject())
            {
                ApplyPath(user, op, attribute.Name, attribute.Value, now);
            }
            return;
        }

        ApplyPath(user, op, operation.Path.Trim(), operation.Value, now);
    }

    private static void ApplyPath(AppUser user, string op, string path, JsonElement? value, DateTime now)
    {
        var roleFilter = RoleValueFilter().Match(path);
        if (roleFilter.Success)
        {
            if (op != "remove")
            {
                throw Invalid($"Only remove is supported for '{path}'.", "invalidPath");
            }
            RemoveRoles(user, [roleFilter.Groups["value"].Value]);
            return;
        }

        switch (path.ToLowerInvariant())
        {
            case "active":
                if (op == "remove")
                {
                    throw Invalid("active cannot be removed.", "mutability");
                }
                user.Active = ReadBoolean(value, path);
                break;
            case "roles":
                ApplyRoles(user, op, value, now);
                break;
            case "displayname":
                user.DisplayName = op == "remove" ? null : ReadString(value, path);
                break;
            case "name.givenname":
                user.GivenName = op == "remove" ? null : ReadString(value, path);
                break;
            case "name.familyname":
                user.FamilyName = op == "remove" ? null : ReadString(value, path);
                break;
            case "externalid":
                user.ExternalId = op == "remove" ? null : ReadString(value, path);
                break;
            default:
                throw Invalid($"Unsupported path '{path}'.", "invalidPath");
        }
    }

    private static void ApplyRoles(AppUser user, string op, JsonElement? value, DateTime now)
    {
        if (op == "remove")
        {
            var named = value is null || value.Value.ValueKind == JsonValueKind.Null
                ? user.Roles.Select(r => r.RoleName).ToList()
                : ReadRoleNames(value);
            RemoveRoles(user, named);
            return;
        }

        var wanted = ReadRoleNames(value);
        if (op == "replace")
        {
            RemoveRoles(user, [.. user.Roles.Select(r => r.RoleName).Where(r => !wanted.Contains(r, StringComparer.Ordinal))]);
        }
        foreach (var role in wanted.Where(role => user.Roles.All(r => r.RoleName != role)))
        {
            user.Roles.Add(new UserRole { UserId = user.Id, RoleName = role, GrantedAt = now });
        }
    }

    private static void RemoveRoles(AppUser user, IReadOnlyCollection<string> roleNames)
    {
        // Removing from the navigation collection makes EF Core delete the row,
        // because a role cannot exist without its user (a required relationship).
        user.Roles.RemoveAll(r => roleNames.Contains(r.RoleName, StringComparer.Ordinal));
    }

    private static List<string> ReadRoleNames(JsonElement? value)
    {
        if (value is not { ValueKind: JsonValueKind.Array } array)
        {
            throw Invalid("roles needs an array value such as [{\"value\": \"role\"}].", "invalidValue");
        }

        var names = new List<string>();
        foreach (var item in array.EnumerateArray())
        {
            var name = item.ValueKind switch
            {
                JsonValueKind.String => item.GetString(),
                JsonValueKind.Object when item.TryGetProperty("value", out var inner) && inner.ValueKind == JsonValueKind.String
                    => inner.GetString(),
                _ => null,
            };
            if (string.IsNullOrWhiteSpace(name) || name.Length > 100)
            {
                throw Invalid("Each role needs a non-empty string value of at most 100 characters.", "invalidValue");
            }
            if (!names.Contains(name, StringComparer.Ordinal))
            {
                names.Add(name);
            }
        }
        return names;
    }

    private static bool ReadBoolean(JsonElement? value, string path)
    {
        // Entra ID sends booleans as the strings "True" and "False".
        return value?.ValueKind switch
        {
            JsonValueKind.True => true,
            JsonValueKind.False => false,
            JsonValueKind.String when bool.TryParse(value.Value.GetString(), out var parsed) => parsed,
            _ => throw Invalid($"{path} needs a boolean value.", "invalidValue"),
        };
    }

    private static string ReadString(JsonElement? value, string path)
    {
        if (value is not { ValueKind: JsonValueKind.String } text || string.IsNullOrWhiteSpace(text.GetString()))
        {
            throw Invalid($"{path} needs a non-empty string value.", "invalidValue");
        }
        return text.GetString()!;
    }

    private static PatchException Invalid(string detail, string scimType) => new(new ScimPatchError(detail, scimType));

    [GeneratedRegex("""^roles\[\s*value\s+eq\s+"(?<value>[^"]+)"\s*\]$""", RegexOptions.IgnoreCase)]
    private static partial Regex RoleValueFilter();

    // Used only to unwind out of nested helpers; never escapes Apply.
    private sealed class PatchException(ScimPatchError error) : Exception(error.Detail)
    {
        public ScimPatchError Error { get; } = error;
    }
}
