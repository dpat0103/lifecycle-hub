using System.Net;
using System.Text.Json;

namespace LifecycleHub.DownstreamApp.Tests;

/// <summary>The audit API: who held a role when, and one user's access history.</summary>
public sealed class AuditEndpointTests
{
    [Fact]
    public async Task Requires_a_token()
    {
        using var factory = new ScimAppFactory();
        using var client = factory.CreateScimClient(token: null);
        var response = await client.GetAsync("/api/audit/role-holders?role=app.user");
        Assert.Equal(HttpStatusCode.Unauthorized, response.StatusCode);
    }

    [Theory]
    [InlineData("/api/audit/role-holders")]
    [InlineData("/api/audit/role-holders?role=")]
    [InlineData("/api/audit/role-holders?role=app.user&asOf=yesterday-ish")]
    public async Task Rejects_an_invalid_query(string url)
    {
        using var factory = new ScimAppFactory();
        using var client = factory.CreateScimClient();
        var response = await client.GetAsync(url);
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
    }

    [Fact]
    public async Task History_of_an_unknown_user_is_not_found()
    {
        using var factory = new ScimAppFactory();
        using var client = factory.CreateScimClient();
        var response = await client.GetAsync("/api/audit/users/not-a-guid/history");
        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
    }

    [SqlServerFact]
    public async Task Role_holders_as_of_a_past_instant_include_a_role_since_removed()
    {
        using var factory = new ScimAppFactory(SqlServerFactAttribute.ConnectionString);
        using var client = factory.CreateScimClient();
        var role = $"audit.test.{Guid.NewGuid():N}"[..30];
        var id = await CreateUserAsync(client, role, active: true);
        var removeRole = new { Operations = new[] { new { op = "remove", path = $"roles[value eq \"{role}\"]" } } };
        Assert.Equal(HttpStatusCode.OK, (await client.PatchAsync($"/scim/v2/Users/{id}", ScimAppFactory.Json(removeRole))).StatusCode);

        // Take the instants from the database's own history, so the test does not
        // depend on the test machine's clock agreeing with SQL Server's.
        var history = await GetJsonAsync(client, $"/api/audit/users/{id}/history");
        var interval = history.GetProperty("roles").EnumerateArray().Single(r => r.GetProperty("role").GetString() == role);
        var heldFrom = interval.GetProperty("heldFrom").GetDateTime();
        var heldUntil = interval.GetProperty("heldUntil").GetDateTime();
        var during = heldFrom + ((heldUntil - heldFrom) / 2);

        var then = await GetJsonAsync(client, $"/api/audit/role-holders?role={role}&asOf={Iso(during)}");
        Assert.Equal(id, then.GetProperty("holders").EnumerateArray().Single().GetProperty("id").GetGuid());

        var now = await GetJsonAsync(client, $"/api/audit/role-holders?role={role}");
        Assert.Equal(0, now.GetProperty("count").GetInt32());

        var before = await GetJsonAsync(client, $"/api/audit/role-holders?role={role}&asOf={Iso(heldFrom.AddSeconds(-1))}");
        Assert.Equal(0, before.GetProperty("count").GetInt32());
    }

    [SqlServerFact]
    public async Task Inactive_accounts_are_left_out_unless_asked_for()
    {
        using var factory = new ScimAppFactory(SqlServerFactAttribute.ConnectionString);
        using var client = factory.CreateScimClient();
        var role = $"audit.test.{Guid.NewGuid():N}"[..30];
        await CreateUserAsync(client, role, active: false);

        var active = await GetJsonAsync(client, $"/api/audit/role-holders?role={role}");
        Assert.Equal(0, active.GetProperty("count").GetInt32());
        var all = await GetJsonAsync(client, $"/api/audit/role-holders?role={role}&includeInactive=true");
        Assert.False(all.GetProperty("holders").EnumerateArray().Single().GetProperty("active").GetBoolean());
    }

    private static async Task<Guid> CreateUserAsync(HttpClient client, string role, bool active)
    {
        var suffix = Guid.NewGuid().ToString("N")[..10];
        var body = new
        {
            externalId = $"A{suffix}",
            userName = $"audit-{suffix}@example.test",
            active,
            roles = new[] { new { value = role } },
        };
        var response = await client.PostAsync("/scim/v2/Users", ScimAppFactory.Json(body));
        Assert.Equal(HttpStatusCode.Created, response.StatusCode);
        return JsonDocument.Parse(await response.Content.ReadAsStringAsync()).RootElement.GetProperty("id").GetGuid();
    }

    private static async Task<JsonElement> GetJsonAsync(HttpClient client, string url)
    {
        var response = await client.GetAsync(url);
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        return JsonDocument.Parse(await response.Content.ReadAsStringAsync()).RootElement;
    }

    private static string Iso(DateTime value) => Uri.EscapeDataString(value.ToUniversalTime().ToString("O"));
}
