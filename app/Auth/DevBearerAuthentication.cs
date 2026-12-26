using System.Security.Claims;
using System.Security.Cryptography;
using System.Text;
using System.Text.Encodings.Web;
using LifecycleHub.DownstreamApp.Scim;
using Microsoft.AspNetCore.Authentication;
using Microsoft.Extensions.Options;

namespace LifecycleHub.DownstreamApp.Auth;

/// <summary>Settings for the development-only bearer token (ADR 0011), bound from <c>Scim:DevAuth</c>.</summary>
public sealed class DevBearerOptions : AuthenticationSchemeOptions
{
    public bool Enabled { get; set; }

    public string Token { get; set; } = string.Empty;
}

/// <summary>
/// Accepts <c>Authorization: Bearer &lt;token&gt;</c> when the token equals the configured
/// development token. It stands in for Entra ID token validation (ADR 0005) which is not
/// built yet (ADR 0022), and <see cref="ScimAuthentication"/> refuses to start the app if it is
/// enabled outside the Development environment.
/// </summary>
// AuthenticationHandler is ASP.NET Core's base class for a sign-in scheme. The
// framework calls HandleAuthenticateAsync on every request that needs a user,
// and HandleChallengeAsync when that user is missing or rejected.
public sealed class DevBearerHandler(
    IOptionsMonitor<DevBearerOptions> options,
    ILoggerFactory logger,
    UrlEncoder encoder) : AuthenticationHandler<DevBearerOptions>(options, logger, encoder)
{
    protected override Task<AuthenticateResult> HandleAuthenticateAsync()
    {
        if (!Options.Enabled || string.IsNullOrEmpty(Options.Token))
        {
            return Task.FromResult(AuthenticateResult.Fail("Development bearer authentication is not enabled."));
        }

        string? header = Request.Headers.Authorization;
        if (string.IsNullOrEmpty(header))
        {
            return Task.FromResult(AuthenticateResult.NoResult());
        }
        if (!header.StartsWith("Bearer ", StringComparison.OrdinalIgnoreCase))
        {
            return Task.FromResult(AuthenticateResult.Fail("Expected a bearer token."));
        }

        var presented = Encoding.UTF8.GetBytes(header["Bearer ".Length..].Trim());
        var expected = Encoding.UTF8.GetBytes(Options.Token);
        // A constant-time comparison does not reveal, through response timing, how
        // many leading characters of a guessed token were right.
        if (!CryptographicOperations.FixedTimeEquals(presented, expected))
        {
            return Task.FromResult(AuthenticateResult.Fail("The bearer token is not valid."));
        }

        var identity = new ClaimsIdentity(
            [
                new Claim(ClaimTypes.Name, "lifecycle-hub (development token)"),
                new Claim(ClaimTypes.Role, ScimAuthentication.ProvisionRole),
                // Locally the hub is the only caller and also reads audit history
                // for the operator console. In Azure each role is granted on its own.
                new Claim(ClaimTypes.Role, ScimAuthentication.AuditRole),
            ],
            Scheme.Name);
        var ticket = new AuthenticationTicket(new ClaimsPrincipal(identity), Scheme.Name);
        return Task.FromResult(AuthenticateResult.Success(ticket));
    }

    protected override async Task HandleChallengeAsync(AuthenticationProperties properties)
    {
        Response.Headers.WWWAuthenticate = "Bearer";
        await ScimError.Result(StatusCodes.Status401Unauthorized, "A valid bearer token is required.").ExecuteAsync(Context);
    }

    protected override async Task HandleForbiddenAsync(AuthenticationProperties properties)
    {
        await ScimError.Result(StatusCodes.Status403Forbidden, "The caller does not have the role this endpoint requires.").ExecuteAsync(Context);
    }
}

/// <summary>Registers and guards the SCIM authentication scheme.</summary>
public static class ScimAuthentication
{
    public const string Scheme = "DevBearer";
    public const string Policy = "ScimProvisioner";
    public const string ProvisionRole = "Scim.Provision";
    public const string AuditPolicy = "AuditReader";
    public const string AuditRole = "Audit.Read";

    // "this IServiceCollection" makes this an extension method, so Program.cs can
    // call builder.Services.AddScimAuthentication() as if it were built in.
    public static IServiceCollection AddScimAuthentication(this IServiceCollection services)
    {
        services.AddAuthentication(Scheme).AddScheme<DevBearerOptions, DevBearerHandler>(Scheme, _ => { });
        services.AddOptions<DevBearerOptions>(Scheme).BindConfiguration("Scim:DevAuth");
        services.AddAuthorizationBuilder()
            .AddPolicy(Policy, policy => policy.RequireRole(ProvisionRole))
            .AddPolicy(AuditPolicy, policy => policy.RequireRole(AuditRole));
        return services;
    }

    /// <summary>
    /// Fails startup unless SCIM authentication is safely configured. Checked after
    /// the app is built, so it sees the final configuration from every source.
    /// </summary>
    public static void EnsureConfigured(IConfiguration configuration, IHostEnvironment environment)
    {
        var devAuth = configuration.GetSection("Scim:DevAuth");
        if (!devAuth.GetValue<bool>("Enabled"))
        {
            throw new InvalidOperationException(
                "No SCIM authentication is configured. Entra ID token validation is not built yet (ADR 0022); " +
                "for local development set Scim:DevAuth:Enabled=true in the Development environment.");
        }
        if (!environment.IsDevelopment())
        {
            throw new InvalidOperationException(
                $"Scim:DevAuth can only be enabled in the Development environment, not '{environment.EnvironmentName}'.");
        }
        if (string.IsNullOrWhiteSpace(devAuth["Token"]))
        {
            throw new InvalidOperationException("Scim:DevAuth:Token must be set when development authentication is enabled.");
        }
    }
}
