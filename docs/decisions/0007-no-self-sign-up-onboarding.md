# 0007. No self sign-up: demo requests, onboarding by a platform admin, a read-only live demo

- **Status:** Accepted
- **Date:** 2026-12-02

## Context

SupplySense holds a company's purchasing, sales and payment data, and every company is a Keycloak organization with
its own roles and limits (ADR 0003). Before this decision the only public page was "Sign in", and new companies were
created by the seed scripts. Visitors could not learn what the product does, and there was no proper way to start a
new customer.

## Options considered

1. **Self sign-up** (anyone creates a company): fast, but anyone can create tenants, roles start unchecked, and it
   does not fit a B2B finance product that is sold with a walkthrough.
2. **Sales-led onboarding**: a public landing page with "Request a demo"; the platform team talks to the business;
   a platform admin then creates the company and invites its first owner, who invites the team.
3. Option 2 plus a **read-only live demo**: a viewer account in a demo company, so visitors can look around first.

## Decision

Option 3. There is no self sign-up.
- `POST /public/demo-requests` (no sign-in, through the gateway with an origin check, a per-visitor hourly limit and
  a hidden "honeypot" field) stores the request and emails the platform team and the visitor.
- Demo requests are readable only by platform admins: row-level security with `tenancy.is_platform_admin()`, set by
  the API after checking the token (migration 0017).
- `POST /platform/companies` (platform admins): creates the Keycloak organization, the company, the owner's sign-in,
  their membership and a "choose your password" email, in that order; the database part is one transaction.
- The live demo is the `demo` user, a viewer at Ember Roasters (`scripts/dev/seed_demo_visitor.py`). Its password is
  shown on the landing page on purpose, so it is separate from every other password.

## Consequences

- The platform admin now runs the whole lifecycle: demo requests, onboarding, suspension, the cloud AI switch.
- Every company starts with exactly one owner chosen by a person; the owner then invites the team (Team & roles).
- If Keycloak succeeds but the database fails, the organization stays in Keycloak; a second attempt reuses it.
- The demo account is read-only by role (the core API refuses every change), but a visitor could change its password
  in Keycloak's account page; running the seed script again resets it. A cloud demo should reset it on a schedule.
- In the cloud, the platform team email goes through SES instead of Mailpit, and the hourly limit should also be set
  at the load balancer or WAF.
