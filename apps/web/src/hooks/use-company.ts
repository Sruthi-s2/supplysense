import { useEffect, useState } from "react";

import { ApiError, api, type Company } from "@/api";

export type CompanyState =
  | { kind: "loading" }
  | { kind: "ready"; company: Company; canManage: (...roles: string[]) => boolean }
  | { kind: "denied"; message: string };

// The company in the address and the person's roles there, checked by the server (all four checks).
export function useCompany(alias: string): CompanyState {
  const [state, setState] = useState<CompanyState>({ kind: "loading" });
  useEffect(() => {
    let current = true;
    setState({ kind: "loading" });
    api
      .myRolesIn(alias)
      .then(({ company }) => {
        if (!current) return;
        const roles = new Set<string>(company.roles);
        setState({ kind: "ready", company, canManage: (...allowed) => allowed.some((role) => roles.has(role)) });
      })
      .catch((error) => {
        if (!current) return;
        const message = error instanceof ApiError && error.status === 403 ? error.message : "Could not load this company.";
        setState({ kind: "denied", message });
      });
    return () => {
      current = false;
    };
  }, [alias]);
  return state;
}
