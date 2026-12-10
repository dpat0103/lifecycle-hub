using System.Collections.Concurrent;
using Microsoft.AspNetCore.Hosting;
using Microsoft.Extensions.Logging;

namespace LifecycleHub.DownstreamApp.Tests;

/// <summary>The caller's correlation ID appears, readably, in the scope of every log line.</summary>
public sealed class CorrelationLoggingTests
{
    [Fact]
    public async Task Correlation_id_is_a_readable_log_scope()
    {
        var capture = new ScopeCapturingProvider();
        using var factory = new ScimAppFactory().WithWebHostBuilder(builder =>
            builder.ConfigureLogging(logging => logging.AddProvider(capture)));
        using var client = factory.CreateClient();
        client.DefaultRequestHeaders.Authorization = new("Bearer", ScimAppFactory.Token);
        using var request = new HttpRequestMessage(HttpMethod.Get, "/scim/v2/Users");
        request.Headers.Add("X-Correlation-ID", "corr-trace-1");

        using var response = await client.SendAsync(request);

        response.EnsureSuccessStatusCode();
        Assert.Contains("CorrelationId:corr-trace-1", capture.Scopes);
    }

    private sealed class ScopeCapturingProvider : ILoggerProvider
    {
        public ConcurrentBag<string> Scopes { get; } = [];

        public ILogger CreateLogger(string categoryName) => new ScopeLogger(Scopes);

        public void Dispose()
        {
        }

        private sealed class ScopeLogger(ConcurrentBag<string> scopes) : ILogger
        {
            public IDisposable? BeginScope<TState>(TState state)
                where TState : notnull
            {
                scopes.Add(state.ToString() ?? string.Empty);
                return null;
            }

            public bool IsEnabled(LogLevel logLevel) => true;

            public void Log<TState>(LogLevel logLevel, EventId eventId, TState state, Exception? exception, Func<TState, Exception?, string> formatter)
            {
            }
        }
    }
}
