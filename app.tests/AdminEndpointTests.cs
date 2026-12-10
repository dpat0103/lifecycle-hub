using System.Net;
using System.Net.Http.Json;
using System.Text;
using System.Text.Json;

namespace LifecycleHub.DownstreamApp.Tests;

/// <summary>The Development-only admin page and the out-of-band changes it makes.</summary>
public sealed class AdminEndpointTests
{
    [Fact]
    public async Task Page_is_served_in_development()
    {
        using var factory = new ScimAppFactory();
        using var client = factory.CreateClient(new() { AllowAutoRedirect = false });
        var redirect = await client.GetAsync("/admin");
        Assert.Equal(HttpStatusCode.Redirect, redirect.StatusCode);
        var page = await client.GetStringAsync("/admin/index.html");
        Assert.Contains("Downstream App", page);
        Assert.Equal(HttpStatusCode.OK, (await client.GetAsync("/admin/lifecycle.js")).StatusCode);
    }

    [Fact]
    public async Task Grants_removes_and_disables_outside_the_hub()
    {
        using var factory = new ScimAppFactory();
        using var client = factory.CreateClient();
        var created = await client.PostAsJsonAsync("/admin/api/users", new { userName = "local.only@example.test" });
        Assert.Equal(HttpStatusCode.OK, created.StatusCode);
        var id = JsonDocument.Parse(await created.Content.ReadAsStringAsync()).RootElement.GetProperty("id").GetGuid();

        Assert.Equal(HttpStatusCode.OK, (await client.PostAsJsonAsync($"/admin/api/users/{id}/roles", new { role = "tickets.admin" })).StatusCode);
        var user = await SingleUserAsync(client);
        Assert.Equal("tickets.admin", user.GetProperty("roles").EnumerateArray().Single().GetString());
        Assert.Equal(JsonValueKind.Null, user.GetProperty("externalId").ValueKind);

        Assert.Equal(HttpStatusCode.OK, (await client.DeleteAsync($"/admin/api/users/{id}/roles/tickets.admin")).StatusCode);
        Assert.Equal(HttpStatusCode.OK, (await client.PostAsJsonAsync($"/admin/api/users/{id}/active", new { active = false })).StatusCode);
        user = await SingleUserAsync(client);
        Assert.Empty(user.GetProperty("roles").EnumerateArray());
        Assert.False(user.GetProperty("active").GetBoolean());
    }

    [Fact]
    public async Task Refuses_bad_input()
    {
        using var factory = new ScimAppFactory();
        using var client = factory.CreateClient();
        Assert.Equal(HttpStatusCode.BadRequest, (await client.PostAsJsonAsync("/admin/api/users", new { userName = "no-at-sign" })).StatusCode);
        var created = await client.PostAsJsonAsync("/admin/api/users", new { userName = "x@example.test" });
        var id = JsonDocument.Parse(await created.Content.ReadAsStringAsync()).RootElement.GetProperty("id").GetGuid();
        Assert.Equal(HttpStatusCode.BadRequest, (await client.PostAsJsonAsync($"/admin/api/users/{id}/roles", new { role = "bad role!" })).StatusCode);
        Assert.Equal(HttpStatusCode.NotFound, (await client.PostAsJsonAsync($"/admin/api/users/{Guid.NewGuid()}/active", new { active = false })).StatusCode);
        Assert.Equal(HttpStatusCode.Conflict, (await client.PostAsJsonAsync("/admin/api/users", new { userName = "x@example.test" })).StatusCode);
    }

    [Fact]
    public async Task Writes_need_a_json_body()
    {
        // A form post is what another website could send cross-site; it is refused.
        using var factory = new ScimAppFactory();
        using var client = factory.CreateClient();
        using var form = new StringContent("userName=x@example.test", Encoding.UTF8, "application/x-www-form-urlencoded");
        var response = await client.PostAsync("/admin/api/users", form);
        Assert.Equal(HttpStatusCode.UnsupportedMediaType, response.StatusCode);
    }

    private static async Task<JsonElement> SingleUserAsync(HttpClient client)
    {
        var users = JsonDocument.Parse(await client.GetStringAsync("/admin/api/users")).RootElement;
        return users.EnumerateArray().Single();
    }
}
