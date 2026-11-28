// Talks to the gateway only. The browser never holds a token: the session cookie is sent automatically.

export type Role = "owner" | "admin" | "ar" | "ap" | "buyer" | "sales" | "viewer";

export interface User {
  id: string;
  username: string;
  email: string | null;
  name: string | null;
}

export interface Company {
  alias: string;
  name: string;
  roles: Role[];
}

export interface Me {
  user: User;
  platform_admin: boolean;
  companies: Company[];
}

export const ROLE_LABELS: Record<Role, string> = {
  owner: "Owner",
  admin: "Admin",
  ar: "Accounts receivable",
  ap: "Accounts payable",
  buyer: "Buyer",
  sales: "Sales",
  viewer: "Viewer",
};

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function getJson<T>(path: string): Promise<T> {
  const response = await fetch(path, { headers: { Accept: "application/json" } });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new ApiError(response.status, body.detail ?? response.statusText);
  }
  return response.json() as Promise<T>;
}

export const api = {
  session: () => getJson<{ authenticated: boolean }>("/auth/session"),
  me: () => getJson<Me>("/api/me"),
  myRolesIn: (alias: string) =>
    getJson<{ company: Company; user: User }>(`/api/companies/${encodeURIComponent(alias)}/me`),
};

export function initials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]!.toUpperCase())
    .join("");
}

export function signIn(returnTo: string = window.location.pathname): void {
  window.location.assign(`/auth/login?next=${encodeURIComponent(returnTo)}`);
}

export async function signOut(): Promise<void> {
  const response = await fetch("/auth/logout", { method: "POST" });
  const body = await response.json();
  window.location.assign(body.logout_url ?? "/");
}

// Remembers the last company per browser. Storage can be unavailable (private mode), so failures are ignored.
const LAST_COMPANY_KEY = "supplysense.lastCompany";

export function rememberCompany(alias: string): void {
  try {
    localStorage.setItem(LAST_COMPANY_KEY, alias);
  } catch {
    /* not important */
  }
}

export function lastCompany(): string | null {
  try {
    return localStorage.getItem(LAST_COMPANY_KEY);
  } catch {
    return null;
  }
}
