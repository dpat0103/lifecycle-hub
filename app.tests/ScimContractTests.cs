using System.Net;
using System.Text.Json;

namespace LifecycleHub.DownstreamApp.Tests;

/// <summary>
/// Contract tests for the SCIM Users endpoint: the behavior the hub relies on.
/// xUnit creates a new instance of this class for every test, so each test gets a
/// fresh app and an empty database.
/// </summary>
public sealed class ScimContractTests : IDisposable
{
    private readonly ScimAppFactory _factory = new();
    private readonly HttpClient _client;

    public ScimContractTests()
    {
        _client = _factory.CreateScimClient();
    }

    public void Dispose()
    {
        _client.Dispose();
        _factory.Dispose();
    }

    private static object NewUser(string userName = "avery.stone@example.test", string externalId = "W000001", params string[] roles) => new
    {
        schemas = new[] { "urn:ietf:params:scim:schemas:core:2.0:User" },
        externalId,
        userName,
        name = new { givenName = "Avery", familyName = "Stone" },
        displayName = "Avery Stone",
        emails = new[] { new { value = userName, type = "work", primary = true } },
        active = true,
        roles = roles.Select(r => new { value = r }).ToArray(),
    };

    private static object Patch(params object[] operations) => new
    {
        schemas = new[] { "urn:ietf:params:scim:api:messages:2.0:PatchOp" },
        Operations = operations,
    };

    private async Task<JsonElement> CreateAsync(object user)
    {
        var response = await _client.PostAsync("/scim/v2/Users", ScimAppFactory.Json(user));
        Assert.Equal(HttpStatusCode.Created, response.StatusCode);
        return await ReadAsync(response);
    }

    private static async Task<JsonElement> ReadAsync(HttpResponseMessage response) =>
        JsonDocument.Parse(await response.Content.ReadAsStringAsync()).RootElement;

    private static string[] Roles(JsonElement user) =>
        [.. user.GetProperty("roles").EnumerateArray().Select(r => r.GetProperty("value").GetString()!)];

    private static async Task AssertScimErrorAsync(HttpResponseMessage response, HttpStatusCode status, string? scimType = null)
    {
        Assert.Equal(status, response.StatusCode);
        Assert.Equal("application/scim+json", response.Content.Headers.ContentType?.MediaType);
        var body = await ReadAsync(response);
        Assert.Equal("urn:ietf:params:scim:api:messages:2.0:Error", body.GetProperty("schemas")[0].GetString());
        Assert.Equal(((int)status).ToString(System.Globalization.CultureInfo.InvariantCulture), body.GetProperty("status").GetString());
        if (scimType is not null)
        {
            Assert.Equal(scimType, body.GetProperty("scimType").GetString());
        }
    }

    [Fact]
    public async Task Create_returns_201_with_the_resource_and_its_location()
    {
        var response = await _client.PostAsync("/scim/v2/Users", ScimAppFactory.Json(NewUser(roles: ["b.role", "a.role"])));

        Assert.Equal(HttpStatusCode.Created, response.StatusCode);
        Assert.Equal("application/scim+json", response.Content.Headers.ContentType?.MediaType);
        var user = await ReadAsync(response);
        var id = user.GetProperty("id").GetString();
        Assert.Equal($"http://localhost/scim/v2/Users/{id}", response.Headers.Location?.ToString());
        Assert.Equal("avery.stone@example.test", user.GetProperty("userName").GetString());
        Assert.Equal("W000001", user.GetProperty("externalId").GetString());
        Assert.True(user.GetProperty("active").GetBoolean());
        Assert.Equal(["a.role", "b.role"], Roles(user));
        Assert.Equal("User", user.GetProperty("meta").GetProperty("resourceType").GetString());
    }

    [Fact]
    public async Task Create_with_an_existing_userName_in_any_case_is_a_409_conflict()
    {
        await CreateAsync(NewUser());

        var response = await _client.PostAsync("/scim/v2/Users", ScimAppFactory.Json(NewUser("AVERY.STONE@example.test", "W000002")));

        await AssertScimErrorAsync(response, HttpStatusCode.Conflict, "uniqueness");
    }

    [Fact]
    public async Task Create_with_an_existing_externalId_is_a_409_conflict()
    {
        await CreateAsync(NewUser());

        var response = await _client.PostAsync("/scim/v2/Users", ScimAppFactory.Json(NewUser("other@example.test", "W000001")));

        await AssertScimErrorAsync(response, HttpStatusCode.Conflict, "uniqueness");
    }

    [Fact]
    public async Task Create_without_userName_is_a_400()
    {
        var response = await _client.PostAsync("/scim/v2/Users", ScimAppFactory.Json(new { externalId = "W1" }));

        await AssertScimErrorAsync(response, HttpStatusCode.BadRequest, "invalidValue");
    }

    [Fact]
    public async Task Create_with_malformed_json_is_a_400_invalid_syntax()
    {
        var response = await _client.PostAsync("/scim/v2/Users", new StringContent("{not json", System.Text.Encoding.UTF8, "application/scim+json"));

        await AssertScimErrorAsync(response, HttpStatusCode.BadRequest, "invalidSyntax");
    }

    [Fact]
    public async Task Filter_by_userName_finds_the_user_case_insensitively()
    {
        await CreateAsync(NewUser());
        await CreateAsync(NewUser("blake.reed@example.test", "W000002"));

        var response = await _client.GetAsync("/scim/v2/Users?filter=" + Uri.EscapeDataString("userName eq \"Avery.Stone@example.test\""));

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        var list = await ReadAsync(response);
        Assert.Equal(1, list.GetProperty("totalResults").GetInt32());
        Assert.Equal("W000001", list.GetProperty("Resources")[0].GetProperty("externalId").GetString());
    }

    [Fact]
    public async Task Filter_by_externalId_finds_the_user()
    {
        await CreateAsync(NewUser());

        var list = await ReadAsync(await _client.GetAsync("/scim/v2/Users?filter=" + Uri.EscapeDataString("externalId eq \"W000001\"")));

        Assert.Equal(1, list.GetProperty("totalResults").GetInt32());
    }

    [Fact]
    public async Task Filter_with_no_match_returns_an_empty_list()
    {
        var list = await ReadAsync(await _client.GetAsync("/scim/v2/Users?filter=" + Uri.EscapeDataString("userName eq \"nobody@example.test\"")));

        Assert.Equal(0, list.GetProperty("totalResults").GetInt32());
        Assert.Equal(0, list.GetProperty("Resources").GetArrayLength());
    }

    [Fact]
    public async Task Unsupported_filter_is_a_400_invalid_filter()
    {
        var response = await _client.GetAsync("/scim/v2/Users?filter=" + Uri.EscapeDataString("displayName co \"Av\""));

        await AssertScimErrorAsync(response, HttpStatusCode.BadRequest, "invalidFilter");
    }

    [Fact]
    public async Task List_pages_with_startIndex_and_count()
    {
        foreach (var n in Enumerable.Range(1, 3))
        {
            await CreateAsync(NewUser($"user{n}@example.test", $"W00000{n}"));
        }

        var page = await ReadAsync(await _client.GetAsync("/scim/v2/Users?startIndex=2&count=1"));

        Assert.Equal(3, page.GetProperty("totalResults").GetInt32());
        Assert.Equal(1, page.GetProperty("itemsPerPage").GetInt32());
        Assert.Equal("user2@example.test", page.GetProperty("Resources")[0].GetProperty("userName").GetString());
    }

    [Fact]
    public async Task Get_returns_the_user()
    {
        var created = await CreateAsync(NewUser(roles: ["app.user"]));
        var id = created.GetProperty("id").GetString();

        var response = await _client.GetAsync($"/scim/v2/Users/{id}");

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        Assert.Equal(["app.user"], Roles(await ReadAsync(response)));
    }

    [Theory]
    [InlineData("4f1d8a51-0c2b-4c6e-9d8f-5a6b7c8d9e0f")]
    [InlineData("not-a-guid")]
    public async Task Get_unknown_user_is_a_404(string id)
    {
        await AssertScimErrorAsync(await _client.GetAsync($"/scim/v2/Users/{id}"), HttpStatusCode.NotFound);
    }

    [Fact]
    public async Task Patch_active_false_deactivates_and_keeps_roles()
    {
        var id = (await CreateAsync(NewUser(roles: ["app.user"]))).GetProperty("id").GetString();

        var response = await _client.PatchAsync($"/scim/v2/Users/{id}", ScimAppFactory.Json(Patch(new { op = "replace", path = "active", value = false })));

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        var user = await ReadAsync(response);
        Assert.False(user.GetProperty("active").GetBoolean());
        Assert.Equal(["app.user"], Roles(user));
    }

    [Fact]
    public async Task Patch_without_path_accepts_the_entra_string_boolean_form()
    {
        var id = (await CreateAsync(NewUser())).GetProperty("id").GetString();

        var response = await _client.PatchAsync($"/scim/v2/Users/{id}", ScimAppFactory.Json(Patch(new { op = "Replace", value = new { active = "False" } })));

        Assert.False((await ReadAsync(response)).GetProperty("active").GetBoolean());
    }

    [Fact]
    public async Task Patch_roles_adds_then_removes_in_one_request()
    {
        var id = (await CreateAsync(NewUser(roles: ["app.user", "deploy.engineer"]))).GetProperty("id").GetString();

        var response = await _client.PatchAsync(
            $"/scim/v2/Users/{id}",
            ScimAppFactory.Json(Patch(
                new { op = "add", path = "roles", value = new[] { new { value = "reports.editor" }, new { value = "app.user" } } },
                new { op = "remove", path = "roles[value eq \"deploy.engineer\"]" })));

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        Assert.Equal(["app.user", "reports.editor"], Roles(await ReadAsync(response)));
        var reread = await ReadAsync(await _client.GetAsync($"/scim/v2/Users/{id}"));
        Assert.Equal(["app.user", "reports.editor"], Roles(reread));
    }

    [Fact]
    public async Task Patch_replace_roles_sets_exactly_those_roles()
    {
        var id = (await CreateAsync(NewUser(roles: ["a", "b"]))).GetProperty("id").GetString();

        var response = await _client.PatchAsync(
            $"/scim/v2/Users/{id}",
            ScimAppFactory.Json(Patch(new { op = "replace", path = "roles", value = new[] { new { value = "b" }, new { value = "c" } } })));

        Assert.Equal(["b", "c"], Roles(await ReadAsync(response)));
    }

    [Fact]
    public async Task Invalid_patch_is_a_400_and_changes_nothing()
    {
        var id = (await CreateAsync(NewUser(roles: ["app.user"]))).GetProperty("id").GetString();

        var response = await _client.PatchAsync(
            $"/scim/v2/Users/{id}",
            ScimAppFactory.Json(Patch(
                new { op = "replace", path = "active", value = false },
                new { op = "replace", path = "nickName", value = "Ave" })));

        await AssertScimErrorAsync(response, HttpStatusCode.BadRequest, "invalidPath");
        var user = await ReadAsync(await _client.GetAsync($"/scim/v2/Users/{id}"));
        Assert.True(user.GetProperty("active").GetBoolean());
    }

    [Theory]
    [InlineData("""{"schemas":["urn:ietf:params:scim:api:messages:2.0:PatchOp"],"Operations":[]}""", "invalidSyntax")]
    [InlineData("""{"Operations":[{"op":"delete","path":"active"}]}""", "invalidSyntax")]
    [InlineData("""{"Operations":[{"op":"replace","path":"active","value":"maybe"}]}""", "invalidValue")]
    [InlineData("""{"Operations":[{"op":"add","path":"roles","value":"app.user"}]}""", "invalidValue")]
    [InlineData("""{"Operations":[{"op":"remove"}]}""", "noTarget")]
    public async Task Malformed_patch_operations_are_rejected(string body, string scimType)
    {
        var id = (await CreateAsync(NewUser())).GetProperty("id").GetString();

        var response = await _client.PatchAsync($"/scim/v2/Users/{id}", new StringContent(body, System.Text.Encoding.UTF8, "application/scim+json"));

        await AssertScimErrorAsync(response, HttpStatusCode.BadRequest, scimType);
    }

    [Fact]
    public async Task Patch_unknown_user_is_a_404()
    {
        var response = await _client.PatchAsync(
            $"/scim/v2/Users/{Guid.NewGuid()}", ScimAppFactory.Json(Patch(new { op = "replace", path = "active", value = false })));

        await AssertScimErrorAsync(response, HttpStatusCode.NotFound);
    }

    [Theory]
    [InlineData(null)]
    [InlineData("wrong-token")]
    public async Task Requests_without_a_valid_token_are_a_401(string? token)
    {
        using var client = _factory.CreateScimClient(token);

        var response = await client.GetAsync("/scim/v2/Users");

        await AssertScimErrorAsync(response, HttpStatusCode.Unauthorized);
        Assert.Equal("Bearer", response.Headers.WwwAuthenticate.Single().Scheme);
    }

    [Fact]
    public async Task Service_provider_config_describes_the_supported_features()
    {
        var config = await ReadAsync(await _client.GetAsync("/scim/v2/ServiceProviderConfig"));

        Assert.True(config.GetProperty("patch").GetProperty("supported").GetBoolean());
        Assert.False(config.GetProperty("bulk").GetProperty("supported").GetBoolean());
    }

    [Fact]
    public async Task Correlation_id_is_echoed_back()
    {
        using var request = new HttpRequestMessage(HttpMethod.Get, "/scim/v2/Users");
        request.Headers.Add("X-Correlation-ID", "corr-123");

        var response = await _client.SendAsync(request);

        Assert.Equal("corr-123", response.Headers.GetValues("X-Correlation-ID").Single());
    }

    [Fact]
    public async Task Health_needs_no_token()
    {
        using var anonymous = _factory.CreateScimClient(token: null);

        Assert.Equal(HttpStatusCode.OK, (await anonymous.GetAsync("/health")).StatusCode);
    }
}
