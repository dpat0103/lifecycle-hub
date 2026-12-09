namespace LifecycleHub.DownstreamApp.Scim;

/// <summary>
/// A SCIM error response (RFC 7644 Section 3.12). <c>Status</c> is a string in the
/// SCIM schema, which is why it is not an int here.
/// </summary>
public sealed record ScimError(IReadOnlyList<string> Schemas, string Status, string? ScimType, string Detail)
{
    public static IResult Result(int status, string detail, string? scimType = null) =>
        Results.Json(
            new ScimError([ScimConstants.ErrorSchema], status.ToString(System.Globalization.CultureInfo.InvariantCulture), scimType, detail),
            ScimJson.Options,
            ScimConstants.MediaType,
            status);

    public static IResult NotFound(string id) => Result(StatusCodes.Status404NotFound, $"User {id} not found.");
}
