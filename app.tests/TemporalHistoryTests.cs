using System.Net;
using System.Text.Json;
using LifecycleHub.DownstreamApp.Data;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;

namespace LifecycleHub.DownstreamApp.Tests;

/// <summary>Against SQL Server: role changes made through SCIM are kept in temporal history (ADR 0004).</summary>
public sealed class TemporalHistoryTests
{
    [SqlServerFact]
    public async Task Removed_role_stays_in_history()
    {
        using var factory = new ScimAppFactory(SqlServerFactAttribute.ConnectionString);
        using var client = factory.CreateScimClient();
        var suffix = Guid.NewGuid().ToString("N")[..10];
        var create = new
        {
            externalId = $"T{suffix}",
            userName = $"temporal-{suffix}@example.test",
            active = true,
            roles = new[] { new { value = "deploy.engineer" } },
        };
        var created = await client.PostAsync("/scim/v2/Users", ScimAppFactory.Json(create));
        Assert.Equal(HttpStatusCode.Created, created.StatusCode);
        var id = Guid.Parse(JsonDocument.Parse(await created.Content.ReadAsStringAsync()).RootElement.GetProperty("id").GetString()!);

        var patch = new { Operations = new[] { new { op = "remove", path = "roles[value eq \"deploy.engineer\"]" } } };
        var patched = await client.PatchAsync($"/scim/v2/Users/{id}", ScimAppFactory.Json(patch));
        Assert.Equal(HttpStatusCode.OK, patched.StatusCode);

        using var scope = factory.Services.CreateScope();
        var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
        Assert.Empty(await db.UserRoles.Where(r => r.UserId == id).ToListAsync());
        var history = await db.UserRoles.TemporalAll().Where(r => r.UserId == id).ToListAsync();
        Assert.Equal("deploy.engineer", Assert.Single(history).RoleName);
    }
}
