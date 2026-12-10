using System.Text.RegularExpressions;
using LifecycleHub.DownstreamApp.Audit;
using LifecycleHub.DownstreamApp.Data;
using Microsoft.EntityFrameworkCore;

namespace LifecycleHub.DownstreamApp.Admin;

/// <summary>
/// The app's own admin page, for local development only: it lists users, roles
/// and history, and lets a person change them directly, the way a real app
/// administrator might. Those changes bypass the hub on purpose, so they create
/// the drift that reconciliation must find (ADR 0013).
/// </summary>
/// <remarks>
/// Mapped only in the Development environment and has no sign-in, so it must
/// never be reachable outside a developer's machine. Writes take a JSON body,
/// which a browser only sends cross-site after a CORS preflight that this app
/// never approves, so another website cannot drive it.
/// </remarks>
public static partial class AdminEndpoints
{
    private const int MaxUsers = 500;

    public static WebApplication MapAdminEndpoints(this WebApplication app)
    {
        if (!app.Environment.IsDevelopment())
        {
            return app;
        }
        // Static files are only served in Development too: they are just this page.
        app.UseStaticFiles();
        app.MapGet("/admin", () => Results.Redirect("/admin/index.html"));
        var admin = app.MapGroup("/admin/api");
        admin.MapGet("/users", ListUsersAsync);
        admin.MapGet("/users/{id:guid}/history", async (Guid id, AppDbContext db, CancellationToken ct) =>
            await AuditEndpoints.LoadUserHistoryAsync(db, id, ct) is { } history ? Results.Ok(history) : Results.NotFound());
        admin.MapPost("/users", CreateUserAsync);
        admin.MapPost("/users/{id:guid}/roles", AddRoleAsync);
        admin.MapDelete("/users/{id:guid}/roles/{role}", RemoveRoleAsync);
        admin.MapPost("/users/{id:guid}/active", SetActiveAsync);
        return app;
    }

    private static async Task<IResult> ListUsersAsync(AppDbContext db, string? q, CancellationToken cancellationToken)
    {
        var query = db.Users.AsNoTracking().Include(u => u.Roles).AsQueryable();
        if (!string.IsNullOrWhiteSpace(q))
        {
            var text = q.Trim();
            query = query.Where(u => u.UserName.Contains(text) || (u.ExternalId != null && u.ExternalId.Contains(text))
                || (u.DisplayName != null && u.DisplayName.Contains(text)));
        }
        var users = await query.OrderBy(u => u.UserName).Take(MaxUsers).ToListAsync(cancellationToken);
        return Results.Ok(users.Select(u => new AdminUser(
            u.Id, u.UserName, u.ExternalId, u.DisplayName, u.Active, u.UpdatedAt,
            u.Roles.Select(r => r.RoleName).Order().ToList())));
    }

    private static async Task<IResult> CreateUserAsync(
        CreateLocalUser body, AppDbContext db, TimeProvider time, ILoggerFactory logs, CancellationToken cancellationToken)
    {
        var userName = body.UserName?.Trim() ?? string.Empty;
        if (userName.Length is 0 or > 256 || !userName.Contains('@'))
        {
            return Results.BadRequest(new { error = "userName must be an email-style name of at most 256 characters." });
        }
        if (await db.Users.AnyAsync(u => u.UserName == userName, cancellationToken))
        {
            return Results.Conflict(new { error = $"{userName} already exists." });
        }
        var now = time.GetUtcNow().UtcDateTime;
        var user = new AppUser
        {
            Id = Guid.NewGuid(),
            UserName = userName,
            DisplayName = string.IsNullOrWhiteSpace(body.DisplayName) ? userName : body.DisplayName.Trim()[..Math.Min(body.DisplayName.Trim().Length, 256)],
            Email = userName,
            Active = true,
            CreatedAt = now,
            UpdatedAt = now,
        };
        db.Users.Add(user);
        await db.SaveChangesAsync(cancellationToken);
        OutOfBand(logs, "created local account {UserName} ({Id})", userName, user.Id);
        return Results.Ok(new { user.Id });
    }

    private static async Task<IResult> AddRoleAsync(
        Guid id, RoleChange body, AppDbContext db, TimeProvider time, ILoggerFactory logs, CancellationToken cancellationToken)
    {
        if (body.Role is null || !RoleName().IsMatch(body.Role))
        {
            return Results.BadRequest(new { error = "role must be 1 to 100 letters, digits, dots, underscores or hyphens." });
        }
        var user = await db.Users.Include(u => u.Roles).FirstOrDefaultAsync(u => u.Id == id, cancellationToken);
        if (user is null)
        {
            return Results.NotFound(new { error = "No such user." });
        }
        if (user.Roles.Any(r => r.RoleName == body.Role))
        {
            return Results.Ok(new { changed = false });
        }
        var now = time.GetUtcNow().UtcDateTime;
        user.Roles.Add(new UserRole { UserId = id, RoleName = body.Role, GrantedAt = now });
        user.UpdatedAt = now;
        await db.SaveChangesAsync(cancellationToken);
        OutOfBand(logs, "granted {Role} to {UserName}", body.Role, user.UserName);
        return Results.Ok(new { changed = true });
    }

    private static async Task<IResult> RemoveRoleAsync(
        Guid id, string role, AppDbContext db, TimeProvider time, ILoggerFactory logs, CancellationToken cancellationToken)
    {
        var user = await db.Users.Include(u => u.Roles).FirstOrDefaultAsync(u => u.Id == id, cancellationToken);
        if (user is null)
        {
            return Results.NotFound(new { error = "No such user." });
        }
        var held = user.Roles.FirstOrDefault(r => r.RoleName == role);
        if (held is null)
        {
            return Results.Ok(new { changed = false });
        }
        user.Roles.Remove(held);
        user.UpdatedAt = time.GetUtcNow().UtcDateTime;
        await db.SaveChangesAsync(cancellationToken);
        OutOfBand(logs, "removed {Role} from {UserName}", role, user.UserName);
        return Results.Ok(new { changed = true });
    }

    private static async Task<IResult> SetActiveAsync(
        Guid id, ActiveChange body, AppDbContext db, TimeProvider time, ILoggerFactory logs, CancellationToken cancellationToken)
    {
        var user = await db.Users.FirstOrDefaultAsync(u => u.Id == id, cancellationToken);
        if (user is null)
        {
            return Results.NotFound(new { error = "No such user." });
        }
        if (user.Active == body.Active)
        {
            return Results.Ok(new { changed = false });
        }
        user.Active = body.Active;
        user.UpdatedAt = time.GetUtcNow().UtcDateTime;
        await db.SaveChangesAsync(cancellationToken);
        OutOfBand(logs, "set {UserName} active={Active}", user.UserName, body.Active);
        return Results.Ok(new { changed = true });
    }

    // Logged as a warning because a change outside the hub is exactly what
    // reconciliation exists to catch; the log shows who did it and when.
    private static void OutOfBand(ILoggerFactory logs, string message, params object?[] args) =>
        logs.CreateLogger("LifecycleHub.DownstreamApp.Admin").LogWarning("Out-of-band admin change: " + message, args);

    [GeneratedRegex("^[A-Za-z0-9._-]{1,100}$")]
    private static partial Regex RoleName();
}

public sealed record AdminUser(Guid Id, string UserName, string? ExternalId, string? DisplayName, bool Active, DateTime UpdatedAt, IReadOnlyList<string> Roles);

public sealed record CreateLocalUser(string? UserName, string? DisplayName);

public sealed record RoleChange(string? Role);

public sealed record ActiveChange(bool Active);
