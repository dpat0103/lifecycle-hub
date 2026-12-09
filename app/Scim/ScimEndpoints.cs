using LifecycleHub.DownstreamApp.Auth;
using LifecycleHub.DownstreamApp.Data;
using Microsoft.EntityFrameworkCore;

namespace LifecycleHub.DownstreamApp.Scim;

/// <summary>
/// The SCIM 2.0 Users endpoint the hub provisions through (RFC 7644). Only the
/// subset the hub needs is implemented; anything else answers with a SCIM error.
/// </summary>
public static class ScimEndpoints
{
    private const int DefaultCount = 100;
    private const int MaxCount = 200;
    private const string LoggerCategory = "LifecycleHub.DownstreamApp.Scim";

    public static IEndpointRouteBuilder MapScimEndpoints(this IEndpointRouteBuilder app)
    {
        // A route group shares a prefix and settings; every endpoint below requires
        // the provisioning policy, so no endpoint can be added without auth by accident.
        var scim = app.MapGroup("/scim/v2").RequireAuthorization(ScimAuthentication.Policy);
        scim.MapGet("/ServiceProviderConfig", GetServiceProviderConfig);
        scim.MapGet("/Users", ListUsersAsync);
        scim.MapGet("/Users/{id}", GetUserAsync);
        scim.MapPost("/Users", CreateUserAsync);
        scim.MapPatch("/Users/{id}", PatchUserAsync);
        return app;
    }

    private static IResult GetServiceProviderConfig() => Results.Json(
        new
        {
            schemas = new[] { ScimConstants.ServiceProviderConfigSchema },
            patch = new { supported = true },
            bulk = new { supported = false, maxOperations = 0, maxPayloadSize = 0 },
            filter = new { supported = true, maxResults = MaxCount },
            changePassword = new { supported = false },
            sort = new { supported = false },
            etag = new { supported = false },
            authenticationSchemes = new[]
            {
                new { type = "oauthbearertoken", name = "OAuth Bearer Token", description = "Bearer token in the Authorization header." },
            },
        },
        ScimJson.Options,
        ScimConstants.MediaType);

    // Minimal API handlers get their parameters by name and type: route values and
    // query strings by name, the body from JSON, and services from dependency
    // injection. Methods returning Task<IResult> run asynchronously, the C#
    // equivalent of an "async def" handler.
    private static async Task<IResult> ListUsersAsync(
        AppDbContext db, HttpRequest request, string? filter, int? startIndex, int? count, CancellationToken cancellationToken)
    {
        var query = db.Users.AsNoTracking().Include(u => u.Roles).AsQueryable();
        if (!string.IsNullOrWhiteSpace(filter))
        {
            if (!ScimFilter.TryParse(filter, out var parsed) || parsed is null)
            {
                return ScimError.Result(
                    StatusCodes.Status400BadRequest,
                    "Only 'userName eq \"value\"' and 'externalId eq \"value\"' filters are supported.",
                    "invalidFilter");
            }
            // SCIM userName is case-insensitive (RFC 7643 Section 4.1.1). ToLower
            // translates to LOWER() in SQL, so the database and tests agree.
            var value = parsed.Value;
            var lowered = value.ToLowerInvariant();
            query = parsed.Attribute == ScimFilter.UserName
                ? query.Where(u => u.UserName.ToLower() == lowered)
                : query.Where(u => u.ExternalId == value);
        }

        var start = Math.Max(startIndex ?? 1, 1);
        var take = Math.Clamp(count ?? DefaultCount, 0, MaxCount);
        var total = await query.CountAsync(cancellationToken);
        var users = await query.OrderBy(u => u.UserName).Skip(start - 1).Take(take).ToListAsync(cancellationToken);
        var resources = users.Select(u => ScimUserResource.From(u, LocationOf(request, u.Id))).ToList();
        return Results.Json(
            new ScimListResponse<ScimUserResource>([ScimConstants.ListResponseSchema], total, start, resources.Count, resources),
            ScimJson.Options,
            ScimConstants.MediaType);
    }

    private static async Task<IResult> GetUserAsync(string id, AppDbContext db, HttpRequest request, CancellationToken cancellationToken)
    {
        var user = await FindUserAsync(db, id, tracked: false, cancellationToken);
        return user is null ? ScimError.NotFound(id) : UserResult(user, request, StatusCodes.Status200OK);
    }

    private static async Task<IResult> CreateUserAsync(
        ScimCreateUserRequest body,
        AppDbContext db,
        TimeProvider time,
        HttpRequest request,
        ILoggerFactory loggers,
        CancellationToken cancellationToken)
    {
        var userName = body.UserName?.Trim();
        if (string.IsNullOrEmpty(userName) || userName.Length > 256)
        {
            return ScimError.Result(StatusCodes.Status400BadRequest, "userName is required and must be at most 256 characters.", "invalidValue");
        }
        var externalId = string.IsNullOrWhiteSpace(body.ExternalId) ? null : body.ExternalId.Trim();
        if (externalId is { Length: > 100 })
        {
            return ScimError.Result(StatusCodes.Status400BadRequest, "externalId must be at most 100 characters.", "invalidValue");
        }
        var roleNames = (body.Roles ?? []).Select(r => r.Value?.Trim()).ToList();
        if (roleNames.Any(r => string.IsNullOrEmpty(r) || r.Length > 100))
        {
            return ScimError.Result(StatusCodes.Status400BadRequest, "Each role needs a value of at most 100 characters.", "invalidValue");
        }

        var lowered = userName.ToLowerInvariant();
        if (await db.Users.AnyAsync(u => u.UserName.ToLower() == lowered, cancellationToken))
        {
            return ScimError.Result(StatusCodes.Status409Conflict, $"A user with userName '{userName}' already exists.", "uniqueness");
        }
        if (externalId is not null && await db.Users.AnyAsync(u => u.ExternalId == externalId, cancellationToken))
        {
            return ScimError.Result(StatusCodes.Status409Conflict, $"A user with externalId '{externalId}' already exists.", "uniqueness");
        }

        var now = time.GetUtcNow().UtcDateTime;
        var user = new AppUser
        {
            Id = Guid.NewGuid(),
            ExternalId = externalId,
            UserName = userName,
            DisplayName = body.DisplayName,
            GivenName = body.Name?.GivenName,
            FamilyName = body.Name?.FamilyName,
            Email = body.Emails?.FirstOrDefault(e => e.Primary)?.Value ?? body.Emails?.FirstOrDefault()?.Value,
            Active = body.Active ?? true,
            CreatedAt = now,
            UpdatedAt = now,
        };
        foreach (var role in roleNames.Distinct(StringComparer.Ordinal))
        {
            user.Roles.Add(new UserRole { UserId = user.Id, RoleName = role!, GrantedAt = now });
        }
        db.Users.Add(user);

        try
        {
            await db.SaveChangesAsync(cancellationToken);
        }
        catch (DbUpdateException)
        {
            // Another request created the same userName or externalId between the
            // check above and this insert; the unique indexes caught it.
            return ScimError.Result(StatusCodes.Status409Conflict, "A user with this userName or externalId already exists.", "uniqueness");
        }

        loggers.CreateLogger(LoggerCategory).LogInformation(
            "Created user {UserId} ({UserName}) active={Active} roles={Roles}", user.Id, user.UserName, user.Active, roleNames);
        request.HttpContext.Response.Headers.Location = LocationOf(request, user.Id);
        return UserResult(user, request, StatusCodes.Status201Created);
    }

    private static async Task<IResult> PatchUserAsync(
        string id,
        ScimPatchRequest body,
        AppDbContext db,
        TimeProvider time,
        HttpRequest request,
        ILoggerFactory loggers,
        CancellationToken cancellationToken)
    {
        var user = await FindUserAsync(db, id, tracked: true, cancellationToken);
        if (user is null)
        {
            return ScimError.NotFound(id);
        }

        var error = ScimPatch.Apply(user, body.Operations, time.GetUtcNow().UtcDateTime);
        if (error is not null)
        {
            return ScimError.Result(StatusCodes.Status400BadRequest, error.Detail, error.ScimType);
        }

        try
        {
            await db.SaveChangesAsync(cancellationToken);
        }
        catch (DbUpdateException)
        {
            return ScimError.Result(StatusCodes.Status409Conflict, "The change conflicts with another user's externalId.", "uniqueness");
        }

        loggers.CreateLogger(LoggerCategory).LogInformation(
            "Patched user {UserId} ({UserName}) active={Active} roles={Roles}",
            user.Id, user.UserName, user.Active, user.Roles.Select(r => r.RoleName));
        return UserResult(user, request, StatusCodes.Status200OK);
    }

    private static async Task<AppUser?> FindUserAsync(AppDbContext db, string id, bool tracked, CancellationToken cancellationToken)
    {
        if (!Guid.TryParse(id, out var userId))
        {
            return null;
        }
        var users = tracked ? db.Users : db.Users.AsNoTracking();
        return await users.Include(u => u.Roles).SingleOrDefaultAsync(u => u.Id == userId, cancellationToken);
    }

    private static IResult UserResult(AppUser user, HttpRequest request, int status) =>
        Results.Json(ScimUserResource.From(user, LocationOf(request, user.Id)), ScimJson.Options, ScimConstants.MediaType, status);

    private static string LocationOf(HttpRequest request, Guid id) => $"{request.Scheme}://{request.Host}/scim/v2/Users/{id}";
}
