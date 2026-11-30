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

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await fetch(path, {
    method,
    headers: { Accept: "application/json", ...(body !== undefined ? { "Content-Type": "application/json" } : {}) },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    // FastAPI sends validation problems as a list; show the first message.
    const detail = Array.isArray(data.detail) ? data.detail[0]?.msg : data.detail;
    throw new ApiError(response.status, detail ?? response.statusText);
  }
  return response.json() as Promise<T>;
}

const getJson = <T,>(path: string) => request<T>("GET", path);

// Partners and connections ----------------------------------------------------

export type ConnectionStatus = "offline" | "invited" | "connected";

export interface Partner {
  id: string;
  name: string;
  is_customer: boolean;
  is_supplier: boolean;
  connection_status: ConnectionStatus;
  contact_email: string | null;
  currency: string;
  payment_terms_days: number;
  credit_limit: string | null;
  status: "active" | "archived";
}

export interface PartnerInput {
  name: string;
  is_customer: boolean;
  is_supplier: boolean;
  contact_email: string | null;
  payment_terms_days: number;
  credit_limit: string | null;
}

export interface CompanyCard {
  alias: string;
  name: string;
}

export interface ConnectionRequest {
  id: string;
  direction: "incoming" | "outgoing";
  other_company: CompanyCard;
  other_is_customer: boolean;
  other_is_supplier: boolean;
  status: "pending" | "accepted" | "declined" | "cancelled";
  message: string | null;
  created_at: string;
}

// Purchasing --------------------------------------------------------------------

export type POStatus = "draft" | "pending_approval" | "approved" | "sent" | "partially_received" | "received" | "cancelled";

export interface POLineInput {
  description: string;
  quantity: string; // decimals travel as strings so no cents are lost
  unit: string;
  unit_price: string;
}

export interface POLine extends POLineInput {
  id: string;
  line_no: number;
  amount: string;
  received_quantity: string;
}

export interface PurchaseOrderInput {
  partner_id: string;
  expected_date: string | null;
  notes: string | null;
  lines: POLineInput[];
}

export interface PurchaseOrderSummary {
  id: string;
  number: string;
  partner_id: string;
  supplier_name: string;
  status: POStatus;
  currency: string;
  order_date: string;
  expected_date: string | null;
  total: string;
  created_at: string;
}

export interface GoodsReceipt {
  id: string;
  number: string;
  received_date: string;
  notes: string | null;
  created_by: string;
  created_at: string;
  lines: { purchase_order_line_id: string; quantity: string }[];
}

export interface PurchaseOrder extends PurchaseOrderSummary {
  notes: string | null;
  created_by: string;
  approved_by: string | null;
  approved_at: string | null;
  sent_at: string | null;
  cancelled_at: string | null;
  approval_limit: string;
  lines: POLine[];
  receipts: GoodsReceipt[];
}

export interface GoodsReceiptInput {
  received_date: string | null;
  notes: string | null;
  lines: { purchase_order_line_id: string; quantity: string }[];
}

export type POAction = "submit" | "approve" | "reject" | "send" | "cancel";

const company = (alias: string) => `/api/companies/${encodeURIComponent(alias)}`;

export const api = {
  session: () => getJson<{ authenticated: boolean }>("/auth/session"),
  me: () => getJson<Me>("/api/me"),
  myRolesIn: (alias: string) => getJson<{ company: Company; user: User }>(`${company(alias)}/me`),

  partners: (alias: string, includeArchived = false) =>
    getJson<Partner[]>(`${company(alias)}/partners${includeArchived ? "?include_archived=true" : ""}`),
  addPartner: (alias: string, data: PartnerInput) => request<Partner>("POST", `${company(alias)}/partners`, data),
  updatePartner: (alias: string, id: string, data: Partial<PartnerInput> & { status?: "active" | "archived" }) =>
    request<Partner>("PATCH", `${company(alias)}/partners/${id}`, data),

  findCompany: (alias: string, other: string) =>
    getJson<CompanyCard>(`${company(alias)}/directory/${encodeURIComponent(other)}`),
  connections: (alias: string) => getJson<ConnectionRequest[]>(`${company(alias)}/connections`),
  connect: (alias: string, data: { to_alias: string; as_customer: boolean; as_supplier: boolean; message: string | null }) =>
    request<ConnectionRequest>("POST", `${company(alias)}/connections`, data),
  answer: (alias: string, id: string, action: "accept" | "decline" | "cancel") =>
    request<ConnectionRequest>("POST", `${company(alias)}/connections/${id}/${action}`),

  purchaseOrders: (alias: string) => getJson<PurchaseOrderSummary[]>(`${company(alias)}/purchase-orders`),
  purchaseOrder: (alias: string, id: string) => getJson<PurchaseOrder>(`${company(alias)}/purchase-orders/${id}`),
  createPurchaseOrder: (alias: string, data: PurchaseOrderInput) =>
    request<PurchaseOrder>("POST", `${company(alias)}/purchase-orders`, data),
  updatePurchaseOrder: (alias: string, id: string, data: PurchaseOrderInput) =>
    request<PurchaseOrder>("PUT", `${company(alias)}/purchase-orders/${id}`, data),
  purchaseOrderAction: (alias: string, id: string, action: POAction) =>
    request<PurchaseOrder>("POST", `${company(alias)}/purchase-orders/${id}/${action}`),
  receiveGoods: (alias: string, id: string, data: GoodsReceiptInput) =>
    request<PurchaseOrder>("POST", `${company(alias)}/purchase-orders/${id}/receipts`, data),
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
