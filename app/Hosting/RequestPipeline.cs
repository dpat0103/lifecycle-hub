using LifecycleHub.DownstreamApp.Scim;
using Microsoft.AspNetCore.Diagnostics;

namespace LifecycleHub.DownstreamApp.Hosting;

/// <summary>Middleware shared by every endpoint: correlation IDs and SCIM-shaped errors.</summary>
public static class RequestPipeline
{
    public const string CorrelationHeader = "X-Correlation-ID";

    /// <summary>
    /// Puts the caller's correlation ID into every log line written while handling
    /// the request, and echoes it back, so one HR change can be traced from the hub
    /// through this app (AGENTS.md Section 8).
    /// </summary>
    public static IApplicationBuilder UseCorrelationId(this IApplicationBuilder app) =>
        app.Use(async (context, next) =>
        {
            var correlationId = context.Request.Headers[CorrelationHeader].FirstOrDefault();
            if (string.IsNullOrWhiteSpace(correlationId) || correlationId.Length > 100)
            {
                correlationId = Guid.NewGuid().ToString();
            }
            context.Response.Headers[CorrelationHeader] = correlationId;
            var logger = context.RequestServices.GetRequiredService<ILoggerFactory>().CreateLogger("LifecycleHub.DownstreamApp.Request");
            // A message-template scope prints as "CorrelationId:<id>" on the console and
            // is still a structured CorrelationId property for Application Insights.
            using (logger.BeginScope("CorrelationId:{CorrelationId}", correlationId))
            {
                await next(context);
            }
        });

    /// <summary>
    /// Turns unhandled exceptions into SCIM error responses. A malformed request body
    /// becomes 400 invalidSyntax; anything else is a 500 whose details stay in the log.
    /// </summary>
    public static IApplicationBuilder UseScimErrors(this IApplicationBuilder app) =>
        app.UseExceptionHandler(handler => handler.Run(async context =>
        {
            var error = context.Features.Get<IExceptionHandlerFeature>()?.Error;
            var result = error is BadHttpRequestException badRequest
                ? ScimError.Result(badRequest.StatusCode, "The request body is not valid JSON for this endpoint.", "invalidSyntax")
                : ScimError.Result(StatusCodes.Status500InternalServerError, "An unexpected error occurred.");
            await result.ExecuteAsync(context);
        }));
}
