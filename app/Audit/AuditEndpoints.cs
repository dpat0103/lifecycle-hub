using System.Globalization;
using LifecycleHub.DownstreamApp.Auth;
using LifecycleHub.DownstreamApp.Data;
using Microsoft.EntityFrameworkCore;

namespace LifecycleHub.DownstreamApp.Audit;

/// <summary>
/// Answers audit questions from the app's own temporal history (ADR 0004): who
/// held a role at a point in time, and how one user's access changed. Because
/// the history is kept by SQL Server itself, it covers every change, whoever made it.
/// </summary>
public static class AuditEndpoints
{
    public static IEndpointRouteBuilder MapAuditEndpoints(this IEndpointRouteBuilder app)
    {
        var audit = app.MapGroup("/api/audit").RequireAuthorization(ScimAuthentication.AuditPolicy);
        audit.MapGet("/role-holders", RoleHoldersAsync);
        audit.MapGet("/users/{id}/history", UserHistoryAsync);
        return app;
    }

    /// <summary>
    /// The accounts that held <paramref name="role"/> at <paramref name="asOf"/> (UTC,
    /// default now). By default only active accounts count, because an inactive
    /// account keeps its roles but cannot use them (ADR 0012).
    /// </summary>
    private static async Task<IResult> RoleHoldersAsync(
        AppDbContext db,
        TimeProvider clock,
        string? role,
        string? asOf,
        bool? includeInactive,
        CancellationToken cancellationToken)
    {
        if (string.IsNullOrWhiteSpace(role))
        {
            return Problem("The role query parameter is required.");
        }
        if (!TryParseInstant(asOf, clock, out var instant))
        {
            return Problem("asOf must be an ISO 8601 date and time, for example 2026-12-01T09:00:00Z.");
        }

        // TemporalAsOf reads each table as it was at that instant, from the live
        // table and its history table together.
        var holders = await (
            from r in db.UserRoles.TemporalAsOf(instant)
            join u in db.Users.TemporalAsOf(instant) on r.UserId equals u.Id
            where r.RoleName == role && (includeInactive == true || u.Active)
            orderby u.UserName
            select new RoleHolder(u.Id, u.UserName, u.ExternalId, u.Active, r.GrantedAt))
            .ToListAsync(cancellationToken);

        return Results.Ok(new RoleHoldersResponse(role, instant, includeInactive == true, holders.Count, holders));
    }

    /// <summary>Every version of one user and every role they ever held, with when it was held.</summary>
    private static async Task<IResult> UserHistoryAsync(AppDbContext db, string id, CancellationToken cancellationToken)
    {
        if (!Guid.TryParse(id, out var userId))
        {
            return Results.NotFound();
        }
        var history = await LoadUserHistoryAsync(db, userId, cancellationToken);
        return history is null ? Results.NotFound() : Results.Ok(history);
    }

    /// <summary>A user's history from the temporal tables, or null if the user never existed.</summary>
    internal static async Task<UserHistoryResponse?> LoadUserHistoryAsync(AppDbContext db, Guid userId, CancellationToken cancellationToken)
    {
        var versions = await db.Users.TemporalAll()
            .Where(u => u.Id == userId)
            .OrderBy(u => EF.Property<DateTime>(u, "ValidFrom"))
            .Select(u => new UserVersion(
                EF.Property<DateTime>(u, "ValidFrom"),
                EndOrNull(EF.Property<DateTime>(u, "ValidTo")),
                u.UserName,
                u.ExternalId,
                u.Active))
            .ToListAsync(cancellationToken);
        if (versions.Count == 0)
        {
            return null;
        }
        var roles = await db.UserRoles.TemporalAll()
            .Where(r => r.UserId == userId)
            .OrderBy(r => EF.Property<DateTime>(r, "ValidFrom"))
            .Select(r => new RoleInterval(
                r.RoleName,
                EF.Property<DateTime>(r, "ValidFrom"),
                EndOrNull(EF.Property<DateTime>(r, "ValidTo"))))
            .ToListAsync(cancellationToken);
        return new UserHistoryResponse(userId, versions, roles);
    }

    // A current row's period ends at the largest datetime2 value; show that as null ("still held").
    private static DateTime? EndOrNull(DateTime validTo) => validTo.Year >= 9999 ? null : validTo;

    private static bool TryParseInstant(string? text, TimeProvider clock, out DateTime instant)
    {
        if (string.IsNullOrWhiteSpace(text))
        {
            instant = clock.GetUtcNow().UtcDateTime;
            return true;
        }
        if (DateTimeOffset.TryParse(text, CultureInfo.InvariantCulture, DateTimeStyles.AssumeUniversal, out var parsed))
        {
            instant = parsed.UtcDateTime;
            return true;
        }
        instant = default;
        return false;
    }

    private static IResult Problem(string detail) =>
        Results.Problem(detail, statusCode: StatusCodes.Status400BadRequest, title: "Invalid audit query");
}

public sealed record RoleHolder(Guid Id, string UserName, string? ExternalId, bool Active, DateTime GrantedAt);

public sealed record RoleHoldersResponse(string Role, DateTime AsOf, bool IncludeInactive, int Count, IReadOnlyList<RoleHolder> Holders);

public sealed record UserVersion(DateTime ValidFrom, DateTime? ValidTo, string UserName, string? ExternalId, bool Active);

public sealed record RoleInterval(string Role, DateTime HeldFrom, DateTime? HeldUntil);

public sealed record UserHistoryResponse(Guid Id, IReadOnlyList<UserVersion> Versions, IReadOnlyList<RoleInterval> Roles);
