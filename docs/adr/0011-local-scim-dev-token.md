# ADR 0011: Development-only bearer token for the local SCIM endpoint

**Status:** Accepted
**Date:** 2026-12-09

## In plain language

On a developer machine, the hub proves who it is to the C# app with a fixed token from local configuration. The app refuses to start if that mode is switched on anywhere except the Development environment, so it can never be used in Azure.

## Context

ADR 0005 uses Entra ID tokens in Azure, which cannot be issued locally. The SCIM endpoint still needs some authentication locally, so the auth path is exercised.

## Options considered

1. **Development-only static bearer token:** simple, exercises the `Authorization` header path, guarded by the environment.
2. **No auth in Development:** simplest, but local runs never exercise auth and a misconfiguration could expose an open endpoint.
3. **Locally signed JWTs:** closer to Entra, more moving parts.

## Decision

Option 1. Settings `Scim:DevAuth:Enabled` and `Scim:DevAuth:Token`. At startup the app throws if dev auth is enabled and the environment is not Development, or if it is enabled with an empty token. Tokens are compared in constant time. Failures return a SCIM error with status 401.

## Reasoning

<!-- Draft. Owner to revise in their own words. -->
It keeps the hub and app talking through a real `Authorization` header from day one, so swapping in Entra token validation in Phase 2 changes configuration and one authentication scheme, not the endpoints.

## Consequences

* The token lives in the uncommitted `.env` file. `.env.example` holds a placeholder.
* Outside Development, with no Entra configuration yet, the app does not start. That is intentional until Phase 2.
