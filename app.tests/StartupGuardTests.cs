namespace LifecycleHub.DownstreamApp.Tests;

/// <summary>The development token can never be switched on outside Development (ADR 0011).</summary>
public sealed class StartupGuardTests
{
    [Fact]
    public void Dev_auth_outside_development_stops_the_app_from_starting()
    {
        using var factory = new ScimAppFactory(environment: "Production");

        var error = Assert.ThrowsAny<InvalidOperationException>(() => factory.CreateClient());

        Assert.Contains("only be enabled in the Development environment", error.Message, StringComparison.Ordinal);
    }

    [Fact]
    public void No_scim_authentication_at_all_stops_the_app_from_starting()
    {
        using var factory = new ScimAppFactory();
        factory.Settings["Scim:DevAuth:Enabled"] = "false";

        var error = Assert.ThrowsAny<InvalidOperationException>(() => factory.CreateClient());

        Assert.Contains("No SCIM authentication is configured", error.Message, StringComparison.Ordinal);
    }

    [Fact]
    public void Dev_auth_without_a_token_stops_the_app_from_starting()
    {
        using var factory = new ScimAppFactory();
        factory.Settings["Scim:DevAuth:Token"] = " ";

        var error = Assert.ThrowsAny<InvalidOperationException>(() => factory.CreateClient());

        Assert.Contains("Token must be set", error.Message, StringComparison.Ordinal);
    }
}
