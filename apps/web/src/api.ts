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
  responded_at?: string | null;
}

// Partner API keys (a partner's own system sends orders or invoices) --------------

export type ApiScope = "orders:write" | "invoices:write" | "read";

export interface ApiKey {
  id: string;
  prefix: string;
  scopes: ApiScope[];
  expires_at: string;
  revoked_at: string | null;
  last_used_at: string | null;
  created_at: string;
  active: boolean;
}

export interface ApiKeyCreated extends ApiKey {
  key: string; // shown once
}

export interface ApiCall {
  method: string;
  path: string;
  status_code: number;
  created_at: string;
}

// Catalogue ---------------------------------------------------------------------

export interface Product {
  id: string;
  sku: string;
  name: string;
  unit: string;
  unit_price: string;
  currency: string;
  active: boolean;
  stock_on_hand: string;
  reorder_level: string | null;
  low_stock: boolean;
  updated_at: string;
}

export interface ProductInput {
  sku: string;
  name: string;
  unit: string;
  unit_price: string;
  reorder_level: string | null;
  currency: string;
}

// Purchasing --------------------------------------------------------------------

export type POStatus = "draft" | "pending_approval" | "approved" | "sent" | "partially_received" | "received" | "cancelled";

// What a connected supplier has done with a sent PO (their sales order's status).
export type SupplierStatus = "new" | "accepted" | "rejected" | "shipped" | "invoiced" | "cancelled";

export interface POLineInput {
  product_id?: string | null; // from the catalogue; description, unit and price stay editable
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
  supplier_status: SupplierStatus | null; // connected suppliers only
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
  supplier_status_at: string | null;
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

// Sales -------------------------------------------------------------------------

export type SOStatus = "new" | "accepted" | "rejected" | "shipped" | "invoiced" | "cancelled";
export type InvoiceStatus = "draft" | "issued" | "paid" | "cancelled";

export interface SOLine {
  id: string;
  line_no: number;
  description: string;
  quantity: string;
  unit: string;
  unit_price: string;
  amount: string;
}

// Where a document came from: a connected company on SupplySense, a partner's own system (partner API),
// the Document inbox (email or upload), or typed in by a person.
export type Channel = "supplysense" | "api" | "email" | "manual";

export interface SalesOrderSummary {
  id: string;
  number: string;
  partner_id: string;
  customer_name: string;
  customer_reference: string | null;
  status: SOStatus;
  currency: string;
  order_date: string;
  requested_date: string | null;
  total: string;
  connected: boolean; // arrived from the customer's purchase order on SupplySense
  channel: Channel;
  created_at: string;
}

export interface InvoiceSummary {
  id: string;
  number: string;
  sales_order_id: string;
  partner_id: string;
  customer_name: string;
  customer_reference: string | null;
  status: InvoiceStatus;
  currency: string;
  invoice_date: string;
  due_date: string;
  total: string;
  created_at: string;
}

export interface SalesOrder extends SalesOrderSummary {
  notes: string | null;
  created_by: string | null;
  decided_by: string | null;
  decided_at: string | null;
  rejection_reason: string | null;
  shipped_at: string | null;
  cancelled_at: string | null;
  lines: SOLine[];
  invoices: InvoiceSummary[];
}

export interface ReminderRef {
  id: string;
  stage: ReminderStage;
  days_from_due: number;
  amount_due: string;
  delivery: "email" | "no_email" | "not_sent";
  sent_to: string | null;
  subject: string;
  created_at: string;
}

export interface CustomerInvoice extends InvoiceSummary {
  sales_order_number: string;
  connected: boolean;
  reminders: ReminderRef[];
  notes: string | null;
  created_by: string;
  issued_by: string | null;
  issued_at: string | null;
  cancelled_at: string | null;
  paid_at: string | null;
  paid_amount: string | null; // a connected customer pays only what they received
  credit_amount: string;      // credit note agreed in a dispute
  dispute: DisputeRef | null;
  lines: (SOLine & { sales_order_line_id: string | null })[];
}

export interface SalesOrderInput {
  partner_id: string;
  customer_reference: string | null;
  requested_date: string | null;
  notes: string | null;
  lines: POLineInput[];
}

export type SOAction = "accept" | "ship" | "cancel";

// Collections -------------------------------------------------------------------

export type ReminderStage = "before_due" | "due" | "overdue_7" | "overdue_14" | "overdue_30";
export type AgingBucket = "not_due" | "days_1_7" | "days_8_14" | "days_15_30" | "days_over_30";

export interface Receivable {
  invoice_id: string;
  number: string;
  partner_id: string;
  customer_name: string;
  customer_reference: string | null;
  connected: boolean;
  currency: string;
  invoice_date: string;
  due_date: string;
  total: string;
  credit_amount: string;
  paid_amount: string;
  outstanding: string;
  days_overdue: number;
  bucket: AgingBucket;
  last_reminder_stage: ReminderStage | null;
  last_reminder_at: string | null;
  next_stage: ReminderStage | null;
  next_reminder_on: string | null;
  late_risk: number | null;        // chance of being paid more than 7 days late (ML service); advisory
  late_risk_reason: string | null;
}

export interface Receivables {
  as_of: string;
  total_outstanding: string;
  overdue_outstanding: string;
  buckets: Record<AgingBucket, string>;
  invoices: Receivable[];
  risk_model: { trained_at: string; trained_on: number; metrics: Record<string, number> } | null;
}

// Disputes ----------------------------------------------------------------------

export interface DisputeRef {
  id: string;
  number: string;
  status: DisputeStatus;
  escalated: boolean;
}

export type DisputeStatus = "open" | "proposed" | "resolved" | "withdrawn";
export type DisputeReason = "short_delivery" | "price" | "quality" | "wrong_item" | "other";

export interface DisputeSummary {
  id: string;
  number: string;
  side: "buyer" | "seller";
  other_company: string;
  status: DisputeStatus;
  escalated: boolean;
  reason: DisputeReason;
  currency: string;
  invoice_total: string;
  claimed_amount: string;
  proposed_credit: string | null;
  agreed_credit: string | null;
  purchase_order_number: string;
  invoice_number: string;
  invoice_id: string;
  raised_at: string;
  updated_at: string;
}

export interface DisputeEvent {
  id: string;
  side: "buyer" | "seller";
  user_name: string | null;
  kind: "raised" | "comment" | "proposal" | "accepted" | "declined" | "escalated" | "withdrawn";
  amount: string | null;
  message: string | null;
  created_at: string;
}

export interface Dispute extends DisputeSummary {
  description: string;
  buyer_name: string;
  seller_name: string;
  supplier_invoice_number: string;
  customer_invoice_number: string;
  resolved_at: string | null;
  waiting_for: "buyer" | "seller" | null;
  credit_note_limit: string;
  events: DisputeEvent[];
}

export interface DisputeInput {
  supplier_invoice_id: string;
  reason: DisputeReason;
  description: string;
  claimed_amount: string;
}

// Payables (supplier invoices and the three-way match) ------------------------

export type SIStatus = "received" | "matched" | "exception" | "approved" | "paid" | "rejected" | "cancelled";
export type MatchStatus = "matched" | "not_received" | "price_over" | "not_on_po";

export interface SupplierInvoiceSummary {
  id: string;
  number: string;
  supplier_invoice_number: string;
  partner_id: string;
  supplier_name: string;
  purchase_order_id: string;
  purchase_order_number: string;
  status: SIStatus;
  currency: string;
  invoice_date: string;
  due_date: string;
  invoice_total: string;
  payable_total: string;
  credited_amount: string; // credit note agreed in a dispute
  amount_to_pay: string;   // payable total, but never more than the bill after the credit
  connected: boolean;
  channel: Channel;
  created_at: string;
}

export interface SupplierInvoiceLine {
  id: string;
  line_no: number;
  purchase_order_line_id: string | null;
  description: string;
  quantity: string;
  unit: string;
  unit_price: string;
  amount: string;
  po_unit_price: string | null;
  matched_quantity: string;
  payable_amount: string;
  match_status: MatchStatus | null;
  match_note: string | null;
}

export interface SupplierInvoice extends SupplierInvoiceSummary {
  notes: string | null;
  matched_at: string | null;
  created_by: string | null;
  approved_by: string | null;
  approved_at: string | null;
  paid_by: string | null;
  paid_at: string | null;
  paid_amount: string | null;
  rejection_reason: string | null;
  price_tolerance_percent: string;
  payment_approval_limit: string;
  dispute: DisputeRef | null;
  lines: SupplierInvoiceLine[];
}

export interface SupplierInvoiceInput {
  purchase_order_id: string;
  supplier_invoice_number: string;
  invoice_date: string;
  due_date: string | null;
  notes: string | null;
  lines: { purchase_order_line_id: string; quantity: string; unit_price: string }[];
}

export type SIAction = "recheck" | "approve" | "pay";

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

  apiKeys: (alias: string, partnerId: string) => getJson<ApiKey[]>(`${company(alias)}/partners/${partnerId}/api-keys`),
  createApiKey: (alias: string, partnerId: string) =>
    request<ApiKeyCreated>("POST", `${company(alias)}/partners/${partnerId}/api-keys`, {}),
  revokeApiKey: (alias: string, partnerId: string, keyId: string) =>
    request<ApiKey>("POST", `${company(alias)}/partners/${partnerId}/api-keys/${keyId}/revoke`),
  apiCalls: (alias: string, partnerId: string) =>
    getJson<ApiCall[]>(`${company(alias)}/partners/${partnerId}/api-keys/calls`),

  products: (alias: string, includeInactive = false) =>
    getJson<Product[]>(`${company(alias)}/products${includeInactive ? "?include_inactive=true" : ""}`),
  createProduct: (alias: string, data: ProductInput) => request<Product>("POST", `${company(alias)}/products`, data),
  updateProduct: (alias: string, id: string, data: Partial<Omit<ProductInput, "sku" | "currency">> & { active?: boolean }) =>
    request<Product>("PATCH", `${company(alias)}/products/${id}`, data),
  countStock: (alias: string, id: string, onHand: string) =>
    request<Product>("POST", `${company(alias)}/products/${id}/stock-count`, { on_hand: onHand }),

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

  salesOrders: (alias: string) => getJson<SalesOrderSummary[]>(`${company(alias)}/sales-orders`),
  salesOrder: (alias: string, id: string) => getJson<SalesOrder>(`${company(alias)}/sales-orders/${id}`),
  createSalesOrder: (alias: string, data: SalesOrderInput) =>
    request<SalesOrder>("POST", `${company(alias)}/sales-orders`, data),
  salesOrderAction: (alias: string, id: string, action: SOAction) =>
    request<SalesOrder>("POST", `${company(alias)}/sales-orders/${id}/${action}`),
  rejectSalesOrder: (alias: string, id: string, reason: string) =>
    request<SalesOrder>("POST", `${company(alias)}/sales-orders/${id}/reject`, { reason }),
  createInvoice: (alias: string, id: string) =>
    request<CustomerInvoice>("POST", `${company(alias)}/sales-orders/${id}/invoice`, {}),

  customerInvoices: (alias: string) => getJson<InvoiceSummary[]>(`${company(alias)}/customer-invoices`),
  customerInvoice: (alias: string, id: string) => getJson<CustomerInvoice>(`${company(alias)}/customer-invoices/${id}`),
  invoiceAction: (alias: string, id: string, action: "issue" | "cancel") =>
    request<CustomerInvoice>("POST", `${company(alias)}/customer-invoices/${id}/${action}`),

  supplierInvoices: (alias: string) => getJson<SupplierInvoiceSummary[]>(`${company(alias)}/supplier-invoices`),
  supplierInvoice: (alias: string, id: string) => getJson<SupplierInvoice>(`${company(alias)}/supplier-invoices/${id}`),
  createSupplierInvoice: (alias: string, data: SupplierInvoiceInput) =>
    request<SupplierInvoice>("POST", `${company(alias)}/supplier-invoices`, data),
  supplierInvoiceAction: (alias: string, id: string, action: SIAction) =>
    request<SupplierInvoice>("POST", `${company(alias)}/supplier-invoices/${id}/${action}`),
  rejectSupplierInvoice: (alias: string, id: string, reason: string) =>
    request<SupplierInvoice>("POST", `${company(alias)}/supplier-invoices/${id}/reject`, { reason }),

  receivables: (alias: string) => getJson<Receivables>(`${company(alias)}/collections`),
  runReminders: (alias: string) =>
    request<{ as_of: string; sent: (ReminderRef & { invoice_number: string; customer_name: string })[] }>(
      "POST", `${company(alias)}/collections/reminders/run`),
  recordPayment: (alias: string, invoiceId: string, amount: string) =>
    request<{ invoice_id: string; status: "issued" | "paid" }>(
      "POST", `${company(alias)}/collections/invoices/${invoiceId}/payments`, { amount }),

  disputes: (alias: string) => getJson<DisputeSummary[]>(`${company(alias)}/disputes`),
  dispute: (alias: string, id: string) => getJson<Dispute>(`${company(alias)}/disputes/${id}`),
  raiseDispute: (alias: string, data: DisputeInput) => request<Dispute>("POST", `${company(alias)}/disputes`, data),
  disputeAction: (alias: string, id: string, action: "propose" | "accept" | "decline" | "withdraw" | "escalate" | "comments",
                  body: { credit?: string; message?: string | null }) =>
    request<Dispute>("POST", `${company(alias)}/disputes/${id}/${action}`, body),
};

// Team & roles, and the platform admin's companies ------------------------------
export interface TeamMember {
  user_id: string;
  name: string;
  email: string;
  roles: Role[];
  is_you: boolean;
}

export interface RoleLimit {
  role: Role;
  setting: string;
  label: string;
  unit: "amount" | "percent";
  value: string;
  default: string;
}

export interface Team {
  members: TeamMember[];
  limits: RoleLimit[];
  can_manage: boolean;
}

export interface PlatformCompany {
  alias: string;
  name: string;
  status: "active" | "suspended";
  members: number;
  cloud_ai_opt_in: boolean;
  created_at: string;
}

export interface ModelInfo {
  local: { name: string; model: string };
  cloud: { provider: "bedrock" | "anthropic" | "openai"; name: string; model: string; key_set: boolean };
}

export type DemoRequestStatus = "new" | "contacted" | "onboarded" | "declined";

export interface DemoRequest {
  id: string;
  name: string;
  email: string;
  company_name: string;
  job_title: string | null;
  team_size: string | null;
  message: string | null;
  status: DemoRequestStatus;
  company_alias: string | null;
  created_at: string;
}

export interface OnboardInput {
  name: string;
  alias: string;
  owner_name: string;
  owner_email: string;
  demo_request_id?: string;
}

export const teamApi = {
  team: (alias: string) => getJson<Team>(`${company(alias)}/team`),
  setRoles: (alias: string, userId: string, roles: Role[]) =>
    request<Team>("PUT", `${company(alias)}/team/${userId}/roles`, { roles }),
  invite: (alias: string, name: string, email: string, roles: Role[]) =>
    request<{ team: Team; email_sent: boolean }>("POST", `${company(alias)}/team/invite`, { name, email, roles }),
  setLimit: (alias: string, role: string, setting: string, value: string) =>
    request<Team>("PUT", `${company(alias)}/role-settings/${role}/${setting}`, { value }),
  companies: () => getJson<PlatformCompany[]>("/api/platform/companies"),
  setCompanyStatus: (alias: string, status: "active" | "suspended") =>
    request<PlatformCompany[]>("PUT", `/api/platform/companies/${alias}/status`, { status }),
  // No self sign-up: demo requests from the website, then onboarding by a platform admin.
  demoRequests: () => getJson<DemoRequest[]>("/api/platform/demo-requests"),
  setDemoRequestStatus: (id: string, status: Exclude<DemoRequestStatus, "onboarded">) =>
    request<DemoRequest[]>("PUT", `/api/platform/demo-requests/${id}/status`, { status }),
  onboard: (input: OnboardInput) =>
    request<{ company: PlatformCompany; email_sent: boolean }>("POST", "/api/platform/companies", input),
};

// The public landing page (no sign-in) ------------------------------------------------
export interface DemoRequestInput {
  name: string;
  email: string;
  company_name: string;
  job_title?: string;
  team_size?: "1-10" | "11-50" | "51-200" | "200+";
  message?: string;
  website?: string; // hidden from people; only bots fill it in
}

export type DemoAccount = { available: false } | { available: true; username: string; password: string };

export const publicApi = {
  requestDemo: (input: DemoRequestInput) => request<{ received: boolean }>("POST", "/public/demo-requests", input),
  demoAccount: () => getJson<DemoAccount>("/auth/demo-account"),
};

// AI agents ---------------------------------------------------------------------
// A supervisor and specialist agents answer through the gateway (/agents/...). When an agent wants to change
// something, the run pauses with an approval; the agent only acts after the person approves.

export type AgentStepKind = "delegate" | "tool" | "approval" | "action" | "report" | "answer";

export interface AgentStep {
  agent: string;
  kind: AgentStepKind;
  detail: string;
  model?: string;
}

export interface AgentApproval {
  id: string;
  kind: string;
  title: string;
  summary: string;
  agent: string;
}

export interface AgentRun {
  thread_id: string;
  status: "done" | "waiting";
  answer: string | null;
  approval: AgentApproval | null;
  steps: AgentStep[];
  sources: { title: string; source: string }[];
  model: string;
}

export interface CompanyAiSettings {
  platform_cloud_enabled: boolean;
  cloud_opt_in: boolean;
  use_cloud: boolean;
  provider: string;
  can_change: boolean;
}

export type RunStatus = "done" | "waiting" | "failed";

export interface StudioRun {
  id: string;
  kind: "chat" | "workflow";
  workflow: string | null;
  title: string;
  status: RunStatus;
  started_by: "you" | "workflow";
  created_at: string;
  updated_at: string;
}

export interface StudioRunDetail extends Omit<StudioRun, "started_by"> {
  conversation: { question: string; answer: string | null }[];
  steps: AgentStep[];
  approval: AgentApproval | null;
}

export interface AgentWorkflow {
  key: string;
  name: string;
  agent: string;
  description: string;
  enabled: boolean;
  run_at: string;
  last_run: { id: string; status: RunStatus; created_at: string } | null;
  can_change: boolean;
}

export interface AgentWorkflows {
  timezone: string;
  scheduler: boolean;
  workflows: AgentWorkflow[];
}

export interface DocumentRead {
  read: {
    supplier_name?: string;
    supplier_invoice_number?: string;
    invoice_date?: string;
    due_date?: string;
    purchase_order_number?: string;
    currency?: string;
    total?: string;
    lines: { description: string; quantity: string; unit_price: string }[];
    uncertain_fields: string[];
  };
  purchase_order_id: string | null;
  purchase_order_number?: string;
  lines: { purchase_order_line_id: string; po_description: string; quantity: string; unit_price: string }[];
  unmatched: string[];
  warnings: string[];
  model: string;
}

export type IntakeKind = "sales_order" | "purchase_order" | "supplier_invoice";

export interface IntakeLine {
  description: string;
  quantity: string;
  unit_price: string;
  unit?: string;
  product_id?: string | null;
  po_description?: string;
}

export interface IntakeItem {
  id: string;
  kind: IntakeKind;
  source: "email" | "upload";
  filename: string | null;
  sender: string | null;
  subject: string | null;
  status: "pending" | "approving" | "approved" | "rejected" | "failed";
  model: string | null;
  error: string | null;
  created_at: string;
  draft: {
    partner_name?: string;
    reference?: string | null;
    requested_date?: string | null;
    total?: string;
    lines: IntakeLine[];
    warnings: string[];
    read?: { supplier_name?: string; supplier_invoice_number?: string; invoice_date?: string; total?: string };
    purchase_order_number?: string;
  } | null;
  result: { id: string | null; number: string | null; path: string } | null;
}

export interface IntakeInbox {
  items: IntakeItem[];
  kinds: IntakeKind[];
  mailboxes: Partial<Record<IntakeKind, string>>;
  email_on: boolean;
}

export const agentsApi = {
  inbox: (alias: string) => getJson<IntakeInbox>(`/agents/intake?company=${encodeURIComponent(alias)}`),
  checkMail: (alias: string) =>
    request<{ added: number; failed: number }>("POST", `/agents/intake/check-mail?company=${encodeURIComponent(alias)}`),
  uploadToInbox: (alias: string, kind: IntakeKind, filename: string, contentType: string, dataBase64: string) =>
    request<{ added: number }>("POST", "/agents/intake/upload",
      { company: alias, kind, filename, content_type: contentType, data_base64: dataBase64 }),
  decideInbox: (alias: string, id: string, approve: boolean) =>
    request<IntakeItem>("POST", `/agents/intake/${id}/${approve ? "approve" : "reject"}?company=${encodeURIComponent(alias)}`),
  readDocument: (alias: string, filename: string, contentType: string, dataBase64: string) =>
    request<DocumentRead>("POST", "/agents/documents/read",
      { company: alias, filename, content_type: contentType, data_base64: dataBase64 }),
  ask: (alias: string, message: string, threadId?: string | null, agent?: string | null) =>
    request<AgentRun>("POST", "/agents/runs", { company: alias, message, thread_id: threadId ?? null, agent: agent ?? null }),
  decide: (alias: string, threadId: string, approved: boolean) =>
    request<AgentRun>("POST", `/agents/runs/${threadId}/resume`, { company: alias, approved }),
  runs: (alias: string, status?: RunStatus) =>
    getJson<StudioRun[]>(`/agents/studio/runs?company=${encodeURIComponent(alias)}${status ? `&status=${status}` : ""}`),
  run: (alias: string, id: string) =>
    getJson<StudioRunDetail>(`/agents/studio/runs/${id}?company=${encodeURIComponent(alias)}`),
  workflows: (alias: string) => getJson<AgentWorkflows>(`/agents/studio/workflows?company=${encodeURIComponent(alias)}`),
  saveWorkflow: (alias: string, key: string, enabled: boolean, run_at: string) =>
    request<AgentWorkflows>("PUT", `/agents/studio/workflows/${key}?company=${encodeURIComponent(alias)}`, { enabled, run_at }),
  runWorkflow: (alias: string, key: string) =>
    request<AgentRun>("POST", `/agents/studio/workflows/${key}/run?company=${encodeURIComponent(alias)}`),
  companySettings: (alias: string) => getJson<CompanyAiSettings>(`${company(alias)}/ai-settings`),
  setCompanyCloud: (alias: string, cloud_opt_in: boolean) =>
    request<CompanyAiSettings>("PUT", `${company(alias)}/ai-settings`, { cloud_opt_in }),
  modelInfo: () => getJson<ModelInfo>("/agents/model-info"),
  platformSettings: () => getJson<{ cloud_enabled: boolean; provider: string }>("/api/platform/ai-settings"),
  setPlatformCloud: (cloud_enabled: boolean) =>
    request<{ cloud_enabled: boolean; provider: string }>("PUT", "/api/platform/ai-settings", { cloud_enabled }),
};

export function initials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]!.toUpperCase())
    .join("");
}

export function signIn(returnTo: string = window.location.pathname, loginHint?: string): void {
  const hint = loginHint ? `&login_hint=${encodeURIComponent(loginHint)}` : "";
  window.location.assign(`/auth/login?next=${encodeURIComponent(returnTo)}${hint}`);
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
