# ADR 0017: The Downstream App validates Entra tokens with ASP.NET Core's JwtBearer handler

**Status:** Accepted
**Date:** 2026-12-12

## In plain language

The C# app checks every incoming Entra ID token using ASP.NET Core's standard token handler, set up with a few explicit settings: which tenant issued it, which app it is for, and which permission it carries. Nothing is hidden behind a larger library, so every check can be read and explained.

## Context

ADR 0005 requires the app to validate an Entra token on every SCIM and audit request. The app already has authorization policies that require the roles `Scim.Provision` and `Audit.Read` (`app/Auth/DevBearerAuthentication.cs`). The dev token scheme stays for local use (ADR 0011). The owner is learning C# and .NET, so readable, conventional code matters (AGENTS.md Section 2, rule 4). Either option is a new dependency.

## Options considered

1. **`Microsoft.AspNetCore.Authentication.JwtBearer`:** Microsoft's first-party JWT handler, versioned with ASP.NET Core 10. About 20 lines of explicit settings: authority, audience, valid issuer and how the `roles` claim is read. Weakness: Entra specifics are handled by hand, for example v1 and v2 tokens have different issuers.
2. **`Microsoft.Identity.Web`:** Microsoft's higher-level Entra library built on JwtBearer. Less code, and it applies Entra's conventions automatically. Weaknesses: more packages and hidden behavior, and its main extra features (calling downstream APIs, token caches) aren't needed here.

## Decision

Option 1. A second authentication scheme, switched on by configuration (an `Entra` settings section with tenant ID and client ID), not by environment name (AGENTS.md Section 14). It is configured with:

* authority `https://login.microsoftonline.com/<tenant id>/v2.0`, which supplies the signing keys and the v2 issuer
* audience: the app registration's client ID (ADR 0016 sets v2 tokens, whose `aud` is the client ID)
* `MapInboundClaims = false` together with `RoleClaimType = "roles"`, so the existing `RequireRole` policies read the token's `roles` claim unchanged. These two settings must go together: with the default claim mapping on, `roles` is renamed and a `roles` role claim type finds nothing, so every call would get 403
* `Events.OnChallenge` and `Events.OnForbidden` write 401 and 403 in SCIM error format, as `DevBearerHandler` does today

The package version tracks the app's ASP.NET Core version.

## Reasoning

<!-- Draft. Owner to revise in their own words. -->
Every check the app makes is visible in a few lines of configuration, which is what the owner wants to be able to explain. The extra features of Microsoft.Identity.Web would be unused weight.

## Consequences

* T6 must confirm, by decoding a real token from the hub's managed identity, that it is a v2 token with the expected issuer, audience and `roles` claim. If managed identity tokens turn out to be v1 despite ADR 0016's setting, accept the v1 issuer (`https://sts.windows.net/<tenant id>/`) and the v1 audience (the requested resource string, such as the Application ID URI) as well, and record that here.
* Tests sign tokens with a local test key by overriding the JwtBearer options in the test host: a static `Configuration` (or no `Authority`) plus the test signing key. Overriding only the validation parameters isn't enough, because with `Authority` set the handler still fetches Entra's metadata over the network. Tests must go through the same options setup as production so the claim mapping above is covered.
* `ScimAuthentication.EnsureConfigured` changes to accept either a configured Entra scheme or the Development-only dev token.
