namespace LifecycleHub.DownstreamApp.Tests;

/// <summary>
/// A test that needs SQL Server. It is skipped unless TEST_APP_SQL_CONNECTION is set,
/// which scripts/test-integration.ps1 does, so a plain "dotnet test" runs anywhere.
/// </summary>
public sealed class SqlServerFactAttribute : FactAttribute
{
    public const string ConnectionVariable = "TEST_APP_SQL_CONNECTION";

    public SqlServerFactAttribute()
    {
        if (string.IsNullOrEmpty(Environment.GetEnvironmentVariable(ConnectionVariable)))
        {
            Skip = $"{ConnectionVariable} is not set; run scripts/test-integration.ps1";
        }
    }

    public static string ConnectionString => Environment.GetEnvironmentVariable(ConnectionVariable)!;
}
