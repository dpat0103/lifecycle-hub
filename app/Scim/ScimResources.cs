using System.Text.Json;
using System.Text.Json.Serialization;
using LifecycleHub.DownstreamApp.Data;

namespace LifecycleHub.DownstreamApp.Scim;

// Records are immutable data types with value equality, similar to frozen
// dataclasses in Python. The positional parameters become JSON properties; the
// serializer options below turn them into camelCase as SCIM expects.

public sealed record ScimName(string? GivenName, string? FamilyName);

public sealed record ScimEmail(string Value, string? Type = "work", bool Primary = true);

public sealed record ScimRole(string Value);

public sealed record ScimMeta(string ResourceType, DateTime Created, DateTime LastModified, string Location);

/// <summary>A SCIM User as the app returns it.</summary>
public sealed record ScimUserResource(
    IReadOnlyList<string> Schemas,
    string Id,
    string? ExternalId,
    string UserName,
    ScimName Name,
    string? DisplayName,
    IReadOnlyList<ScimEmail>? Emails,
    bool Active,
    IReadOnlyList<ScimRole> Roles,
    ScimMeta Meta)
{
    public static ScimUserResource From(AppUser user, string location) => new(
        [ScimConstants.UserSchema],
        user.Id.ToString(),
        user.ExternalId,
        user.UserName,
        new ScimName(user.GivenName, user.FamilyName),
        user.DisplayName,
        user.Email is null ? null : [new ScimEmail(user.Email)],
        user.Active,
        [.. user.Roles.OrderBy(r => r.RoleName, StringComparer.Ordinal).Select(r => new ScimRole(r.RoleName))],
        new ScimMeta("User", user.CreatedAt, user.UpdatedAt, location));
}

/// <summary>The body of POST /Users. Every field is optional so validation can explain what is missing.</summary>
public sealed record ScimCreateUserRequest(
    IReadOnlyList<string>? Schemas,
    string? ExternalId,
    string? UserName,
    ScimName? Name,
    string? DisplayName,
    IReadOnlyList<ScimEmail>? Emails,
    bool? Active,
    IReadOnlyList<ScimRole>? Roles);

public sealed record ScimListResponse<T>(
    IReadOnlyList<string> Schemas,
    int TotalResults,
    int StartIndex,
    int ItemsPerPage,
    [property: JsonPropertyName("Resources")] IReadOnlyList<T> Resources);

/// <summary>The body of PATCH /Users/{id}.</summary>
public sealed record ScimPatchRequest(IReadOnlyList<string>? Schemas, IReadOnlyList<ScimPatchOperation>? Operations);

/// <summary>
/// One PATCH operation. <c>Value</c> stays raw JSON because SCIM allows a boolean,
/// string, array or object depending on the path.
/// </summary>
public sealed record ScimPatchOperation(string? Op, string? Path, JsonElement? Value);

/// <summary>JSON settings shared by every SCIM response.</summary>
public static class ScimJson
{
    public static readonly JsonSerializerOptions Options = new(JsonSerializerDefaults.Web)
    {
        DefaultIgnoreCondition = JsonIgnoreCondition.WhenWritingNull,
    };
}
