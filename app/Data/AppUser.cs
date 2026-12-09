namespace LifecycleHub.DownstreamApp.Data;

/// <summary>
/// An account in the Downstream App (table <c>dbo.users</c>). The SCIM endpoint
/// exposes it as a SCIM User resource.
/// </summary>
public sealed class AppUser
{
    public Guid Id { get; set; }

    /// <summary>The provisioning client's id for the person; the hub sends the HR worker ID.</summary>
    public string? ExternalId { get; set; }

    public required string UserName { get; set; }

    public string? DisplayName { get; set; }

    public string? GivenName { get; set; }

    public string? FamilyName { get; set; }

    public string? Email { get; set; }

    public bool Active { get; set; }

    public DateTime CreatedAt { get; set; }

    public DateTime UpdatedAt { get; set; }

    // "{ get; } = []" makes the collection non-null from construction, so callers
    // never need a null check. EF Core fills it when roles are included in a query.
    public List<UserRole> Roles { get; } = [];
}
