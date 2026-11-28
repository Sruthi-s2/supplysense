import type { Me } from "../api";

export function NoCompany({ me }: { me: Me }) {
  if (me.platform_admin) {
    return (
      <section>
        <h1>Platform administration</h1>
        <p className="muted">
          Platform admins onboard and manage companies; they do not work inside a company's data. Company onboarding
          arrives in a later step.
        </p>
      </section>
    );
  }
  return (
    <section>
      <h1>No company yet</h1>
      <p className="muted">You are signed in, but no company has given you a role yet. Ask your company's admin to add you.</p>
    </section>
  );
}
