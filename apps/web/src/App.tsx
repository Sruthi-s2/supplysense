import { useEffect, useState } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router";

import { ApiError, api, lastCompany, type Me } from "@/api";
import { AppShell } from "@/components/AppShell";
import { CompanyHome } from "@/components/CompanyHome";
import { FullPageMessage } from "@/components/FullPageMessage";
import { NoCompany } from "@/components/NoCompany";
import { CataloguePage } from "@/components/catalogue/CataloguePage";
import { StudioPage } from "@/components/agents/StudioPage";
import { IntakePage } from "@/components/agents/IntakePage";
import { LandingPage } from "@/components/landing/LandingPage";
import { PartnerPortal } from "@/components/partner-portal/PartnerPortal";
import { AiSettingsPage, CompaniesPage, DemoRequestsPage } from "@/components/platform/PlatformPages";
import { TeamPage } from "@/components/team/TeamPage";
import { CollectionsPage } from "@/components/collections/CollectionsPage";
import { DisputeDetail } from "@/components/disputes/DisputeDetail";
import { DisputesPage } from "@/components/disputes/DisputesPage";
import { PartnersPage } from "@/components/partners/PartnersPage";
import { SupplierInvoiceDetail } from "@/components/payables/SupplierInvoiceDetail";
import { SupplierInvoiceForm } from "@/components/payables/SupplierInvoiceForm";
import { SupplierInvoicesPage } from "@/components/payables/SupplierInvoicesPage";
import { PurchaseOrderDetail } from "@/components/purchasing/PurchaseOrderDetail";
import { PurchaseOrderForm } from "@/components/purchasing/PurchaseOrderForm";
import { PurchaseOrdersPage } from "@/components/purchasing/PurchaseOrdersPage";
import { CustomerInvoiceDetail } from "@/components/sales/CustomerInvoiceDetail";
import { CustomerInvoicesPage } from "@/components/sales/CustomerInvoicesPage";
import { SalesOrderDetail } from "@/components/sales/SalesOrderDetail";
import { SalesOrderForm } from "@/components/sales/SalesOrderForm";
import { SalesOrdersPage } from "@/components/sales/SalesOrdersPage";

type State =
  | { kind: "loading" }
  | { kind: "signed-out" }
  | { kind: "signed-in"; me: Me }
  | { kind: "error"; message: string };

export function App() {
  // The partner demo page plays a partner's own system: it uses the partner's API key, never a SupplySense sign-in.
  const { pathname } = useLocation();
  if (pathname === "/partner-portal" || pathname.startsWith("/partner-portal/")) return <PartnerPortal />;
  return <SignedInApp />;
}

function SignedInApp() {
  const [state, setState] = useState<State>({ kind: "loading" });

  useEffect(() => {
    (async () => {
      try {
        const session = await api.session();
        if (!session.authenticated) return setState({ kind: "signed-out" });
        setState({ kind: "signed-in", me: await api.me() });
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) return setState({ kind: "signed-out" });
        setState({ kind: "error", message: "SupplySense is not reachable right now. Please try again shortly." });
      }
    })();
  }, []);

  if (state.kind === "loading") return <FullPageMessage loading />;
  if (state.kind === "signed-out") return <LandingPage />;
  if (state.kind === "error") return <FullPageMessage message={state.message} />;

  const { me } = state;
  const remembered = lastCompany();
  const start = me.companies.find((c) => c.alias === remembered) ?? me.companies[0];

  return (
    <Routes>
      <Route element={<AppShell me={me} />}>
        <Route index element={start ? <Navigate to={`/c/${start.alias}`} replace /> : <NoCompany me={me} />} />
        <Route path="c/:alias" element={<CompanyHome me={me} />} />
        <Route path="c/:alias/partners" element={<PartnersPage />} />
        <Route path="c/:alias/purchase-orders" element={<PurchaseOrdersPage />} />
        <Route path="c/:alias/purchase-orders/new" element={<PurchaseOrderForm />} />
        <Route path="c/:alias/purchase-orders/:id" element={<PurchaseOrderDetail />} />
        <Route path="c/:alias/purchase-orders/:id/edit" element={<PurchaseOrderForm />} />
        <Route path="c/:alias/sales-orders" element={<SalesOrdersPage />} />
        <Route path="c/:alias/sales-orders/new" element={<SalesOrderForm />} />
        <Route path="c/:alias/sales-orders/:id" element={<SalesOrderDetail />} />
        <Route path="c/:alias/customer-invoices" element={<CustomerInvoicesPage />} />
        <Route path="c/:alias/customer-invoices/:id" element={<CustomerInvoiceDetail />} />
        <Route path="c/:alias/supplier-invoices" element={<SupplierInvoicesPage />} />
        <Route path="c/:alias/supplier-invoices/new" element={<SupplierInvoiceForm />} />
        <Route path="c/:alias/supplier-invoices/:id" element={<SupplierInvoiceDetail />} />
        <Route path="c/:alias/matching" element={<SupplierInvoicesPage mode="matching" />} />
        <Route path="c/:alias/disputes" element={<DisputesPage />} />
        <Route path="c/:alias/disputes/:id" element={<DisputeDetail />} />
        <Route path="c/:alias/collections" element={<CollectionsPage />} />
        <Route path="c/:alias/catalogue" element={<CataloguePage />} />
        <Route path="c/:alias/agents" element={<StudioPage />} />
        <Route path="c/:alias/inbox" element={<IntakePage />} />
        <Route path="c/:alias/team" element={<TeamPage />} />
        <Route path="demo-requests" element={<DemoRequestsPage />} />
        <Route path="companies" element={<CompaniesPage />} />
        <Route path="ai-settings" element={<AiSettingsPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
