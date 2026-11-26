# 0001. Identity: Keycloak, session cookie in the browser, short-lived JWTs inside

- **Status:** Accepted
- **Date:** 2026-11-24

## Context

SupplySense serves many companies (tenants). Every request must answer two questions:
**who is this?** (authentication) and **what may they do, in which company?** (authorization).

The system has a browser frontend, many backend services, background workers, an event bus and AI agents
that act on behalf of users. Agents and workers have no browser, but still need a trustworthy identity with
limited permissions.

## Options considered

1. **Built-in login with sessions only.** Simple. Every service must look up the session store on every request,
   which adds latency, couples services to one store, and gives agents and background jobs no credential of their own.
2. **Built-in login with JWTs only.** Stateless services, but tokens held in the browser are a security risk,
   and an issued token cannot be revoked before it expires. Rebuilds security features that mature tools already provide.
3. **Keycloak (OAuth 2.0 + OpenID Connect), session cookie in the browser, short-lived scoped JWTs inside.**
   Industry-standard protocols, no password handling in our services, safe browser sessions, stateless services,
   and scoped credentials for agents.
4. **Managed identity (AWS Cognito, Okta, Microsoft Entra ID).** Less to operate and certified by the provider,
   but tied to one vendor and hides how identity works.

## Decision

Option 3. Keycloak is the identity provider. The browser holds only an HTTP-only session cookie. The gateway exchanges
the session for a JWT that lives a few minutes and carries the user, company and roles. Services verify the JWT signature
locally. Agents receive their own short-lived token scoped to the acting user's company and to the task, and every agent
action requires approval and is written to the audit log.

## Consequences

- Services never see passwords and verify tokens without a network call.
- Logout is immediate: removing the session stops new tokens from being issued; existing tokens expire within minutes.
- Agents can never exceed the permissions of the user they act for.
- One more component (Keycloak and its database) must be run, secured and patched.
- Because everything uses OpenID Connect, the provider can be swapped for a managed service such as AWS Cognito
  at deployment; this migration will be demonstrated and compared.
