using System.Net.Http.Headers;
using System.Text;
using System.Text.Json;
using LifecycleHub.DownstreamApp.Data;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.AspNetCore.TestHost;
using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Infrastructure;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.DependencyInjection.Extensions;

namespace LifecycleHub.DownstreamApp.Tests;

/// <summary>
/// Starts the Downstream App in memory. By default each factory gets its own EF Core
/// in-memory database; pass a SQL Server connection string to test against the real
/// temporal tables instead.
/// </summary>
public sealed class ScimAppFactory(string? sqlConnectionString = null, string environment = "Development") : WebApplicationFactory<Program>
{
    public const string Token = "test-token";

    private readonly string _databaseName = Guid.NewGuid().ToString();

    public Dictionary<string, string?> Settings { get; } = new()
    {
        ["Scim:DevAuth:Enabled"] = "true",
        ["Scim:DevAuth:Token"] = Token,
        ["ConnectionStrings:App"] = "Server=unused-in-memory",
    };

    protected override void ConfigureWebHost(IWebHostBuilder builder)
    {
        builder.UseEnvironment(environment);
        if (sqlConnectionString is not null)
        {
            Settings["ConnectionStrings:App"] = sqlConnectionString;
        }
        foreach (var (key, value) in Settings)
        {
            builder.UseSetting(key, value);
        }

        if (sqlConnectionString is null)
        {
            builder.ConfigureTestServices(services =>
            {
                // AddDbContext registers both the options and a configuration callback;
                // both must go before a different provider can be registered.
                services.RemoveAll<DbContextOptions<AppDbContext>>();
                services.RemoveAll(typeof(IDbContextOptionsConfiguration<AppDbContext>));
                services.AddDbContext<AppDbContext>(options => options.UseInMemoryDatabase(_databaseName));
            });
        }
    }

    public HttpClient CreateScimClient(string? token = Token)
    {
        var client = CreateClient();
        if (token is not null)
        {
            client.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", token);
        }
        return client;
    }

    public static StringContent Json(object body) =>
        new(JsonSerializer.Serialize(body), Encoding.UTF8, "application/scim+json");
}
