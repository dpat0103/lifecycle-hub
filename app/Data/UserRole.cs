namespace LifecycleHub.DownstreamApp.Data;

/// <summary>
/// One role held by a user (table <c>dbo.user_roles</c>). Removing a role deletes
/// the row; the temporal history table keeps when it was held.
/// </summary>
public sealed class UserRole
{
    public Guid UserId { get; set; }

    public required string RoleName { get; set; }

    public DateTime GrantedAt { get; set; }
}
