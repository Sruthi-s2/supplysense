import { useEffect, useState } from "react";
import { useParams } from "react-router";

import { ApiError, ROLE_LABELS, api, rememberCompany, type Company, type Me } from "../api";

type State = { kind: "loading" } | { kind: "ready"; company: Company } | { kind: "denied"; message: string };

export function CompanyHome({ me }: { me: Me }) {
  const { alias = "" } = useParams();
  const [state, setState] = useState<State>({ kind: "loading" });

  useEffect(() => {
    setState({ kind: "loading" });
    // Ask the server, not just the list from /me: the server runs all four checks for this company.
    api
      .myRolesIn(alias)
      .then(({ company }) => {
        rememberCompany(company.alias);
        setState({ kind: "ready", company });
      })
      .catch((error) => {
        const message = error instanceof ApiError && error.status === 403 ? error.message : "Could not load this company.";
        setState({ kind: "denied", message });
      });
  }, [alias]);

  if (state.kind === "loading") return <p className="muted">Loading…</p>;
  if (state.kind === "denied")
    return (
      <section>
        <h1>No access</h1>
        <p>{state.message}</p>
      </section>
    );

  const { company } = state;
  const firstName = (me.user.name ?? me.user.username).split(" ")[0];

  return (
    <section>
      <p className="muted">Welcome back, {firstName}</p>
      <h1>{company.name}</h1>
      <div className="roles">
        <span className="muted small">Your roles here:</span>
        {company.roles.map((role) => (
          <span key={role} className="chip">
            {ROLE_LABELS[role] ?? role}
          </span>
        ))}
      </div>

      <div className="cards">
        <div className="card">
          <h2>Purchasing</h2>
          <p className="muted">Purchase orders, deliveries and supplier invoices appear here once the module is built.</p>
        </div>
        <div className="card">
          <h2>Sales</h2>
          <p className="muted">Sales orders, invoices and incoming payments appear here once the module is built.</p>
        </div>
        <div className="card">
          <h2>Needs attention</h2>
          <p className="muted">Mismatched invoices, disputes and overdue payments will be listed here.</p>
        </div>
      </div>
    </section>
  );
}
