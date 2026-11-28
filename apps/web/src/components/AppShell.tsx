import { useState } from "react";
import { NavLink, Outlet, useNavigate, useParams } from "react-router";

import { signOut, type Me } from "../api";

// Business modules, in build order. Each becomes a real screen when its step is built.
const MODULES = ["Purchasing", "Sales", "Catalogue & stock", "Matching & disputes", "Collections & cash"];

export function AppShell({ me }: { me: Me }) {
  const { alias } = useParams();
  const navigate = useNavigate();
  const [assistantOpen, setAssistantOpen] = useState(false);
  const displayName = me.user.name ?? me.user.username;

  return (
    <div className="shell">
      <header className="topbar">
        <div className="brand">SupplySense</div>

        {me.companies.length > 0 && (
          <label className="company-switcher">
            <span className="visually-hidden">Company</span>
            <select value={alias ?? ""} onChange={(event) => navigate(`/c/${event.target.value}`)}>
              {!alias && <option value="">Choose a company</option>}
              {me.companies.map((company) => (
                <option key={company.alias} value={company.alias}>
                  {company.name}
                </option>
              ))}
            </select>
          </label>
        )}

        <div className="topbar-right">
          <button className="button" onClick={() => setAssistantOpen((open) => !open)} aria-expanded={assistantOpen}>
            Ask SupplySense
          </button>
          <span className="user-name" title={me.user.email ?? undefined}>
            {displayName}
            {me.platform_admin && <span className="badge">Platform admin</span>}
          </span>
          <button className="button" onClick={() => signOut()}>
            Sign out
          </button>
        </div>
      </header>

      <nav className="sidebar" aria-label="Modules">
        {alias ? (
          <NavLink to={`/c/${alias}`} end className="nav-item">
            Home
          </NavLink>
        ) : (
          <span className="nav-item active">Home</span>
        )}
        {MODULES.map((name) => (
          <span key={name} className="nav-item disabled" aria-disabled="true">
            {name} <span className="soon">soon</span>
          </span>
        ))}
      </nav>

      <main className="content">
        <Outlet />
      </main>

      {assistantOpen && (
        <aside className="assistant" aria-label="Assistant">
          <div className="assistant-header">
            <strong>Ask SupplySense</strong>
            <button className="button button-small" onClick={() => setAssistantOpen(false)}>
              Close
            </button>
          </div>
          <p className="muted">
            The AI assistant will answer questions about this company's data, on every screen. It arrives in a later
            step.
          </p>
        </aside>
      )}
    </div>
  );
}
