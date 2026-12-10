// Entry point of the Downstream App: a small internal business application that
// keeps its own users and roles and exposes a SCIM 2.0 endpoint so the hub can
// provision it (ADR 0001). Data access is EF Core and the API uses minimal APIs
// (ADR 0009); local authentication is a development-only token (ADR 0011).

using LifecycleHub.DownstreamApp.Admin;
using LifecycleHub.DownstreamApp.Audit;
using LifecycleHub.DownstreamApp.Auth;
using LifecycleHub.DownstreamApp.Data;
using LifecycleHub.DownstreamApp.Hosting;
using LifecycleHub.DownstreamApp.Scim;
using Microsoft.EntityFrameworkCore;

var builder = WebApplication.CreateBuilder(args);

builder.Logging.AddSimpleConsole(options =>
{
    options.IncludeScopes = true;
    options.SingleLine = true;
    options.TimestampFormat = "HH:mm:ss ";
});

// Dependency injection: services are registered here and handed to endpoints that
// ask for them. AddDbContext gives each request its own AppDbContext. The
// connection string is read when the first context is created, so configuration
// from every source (environment variables, test overrides) is already loaded.
builder.Services.AddDbContext<AppDbContext>((services, options) =>
{
    var connectionString = services.GetRequiredService<IConfiguration>().GetConnectionString("App")
        ?? throw new InvalidOperationException("ConnectionStrings:App is not set.");
    options.UseSqlServer(connectionString);
});
builder.Services.AddSingleton(TimeProvider.System);
builder.Services.AddScimAuthentication();

var app = builder.Build();

ScimAuthentication.EnsureConfigured(app.Configuration, app.Environment);

app.UseScimErrors();
app.UseCorrelationId();
app.UseAuthentication();
app.UseAuthorization();

app.MapGet("/health", () => Results.Ok(new { status = "ok" }));
app.MapScimEndpoints();
app.MapAuditEndpoints();
app.MapAdminEndpoints();

app.Run();

// Lets the test project start the app in memory with WebApplicationFactory<Program>.
public partial class Program;
