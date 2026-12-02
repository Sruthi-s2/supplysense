import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { SupplierInvoiceForm } from "@/components/payables/SupplierInvoiceForm";

const PO_SUMMARY = { id: "po7", number: "PO-00007", partner_id: "p2", supplier_name: "Bean Barn", status: "partially_received",
                     currency: "USD", order_date: "2026-11-20", expected_date: null, total: "300", supplier_status: null, created_at: "" };
const PO = { ...PO_SUMMARY, notes: null, lines: [
  { id: "pl1", line_no: 1, description: "Espresso beans 1kg", quantity: "10", unit: "kg", unit_price: "18", amount: "180", received_quantity: "8" },
  { id: "pl2", line_no: 2, description: "Paper cups", quantity: "4", unit: "box", unit_price: "30", amount: "120", received_quantity: "4" },
] };
const READ = {
  read: { supplier_name: "Bean Barn Ltd", supplier_invoice_number: "BB-1042", invoice_date: "2026-11-28", total: "144", currency: "USD",
          lines: [{ description: "Espresso beans 1kg", quantity: "8", unit_price: "18" }], uncertain_fields: ["due_date"] },
  purchase_order_id: "po7", purchase_order_number: "PO-00007",
  lines: [{ purchase_order_line_id: "pl1", po_description: "Espresso beans 1kg", quantity: "8", unit_price: "18" }],
  unmatched: [], warnings: ["The agent was unsure about: due_date."], model: "Local model (Qwen)",
};

afterEach(() => vi.unstubAllGlobals());

describe("Document agent on the supplier invoice form", () => {
  it("reads a file and fills in the form without saving", async () => {
    const calls: { method: string; path: string; body?: any }[] = [];
    vi.stubGlobal("fetch", vi.fn(async (path: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      calls.push({ method, path, body: init?.body ? JSON.parse(init.body as string) : undefined });
      const json = (b: unknown) => new Response(JSON.stringify(b), { status: 200 });
      if (path.endsWith("/me")) return json({ company: { alias: "ember", name: "Ember", roles: ["ap"] }, user: {} });
      if (path === "/agents/documents/read") return json(READ);
      if (path.includes("/purchase-orders/")) return json(PO);
      if (path.includes("/purchase-orders")) return json([PO_SUMMARY]);
      if (path.includes("/partners")) return json([{ id: "p2", connection_status: "offline" }]);
      return new Response("{}", { status: 404 });
    }));
    const user = userEvent.setup();
    render(<MemoryRouter initialEntries={["/c/ember/supplier-invoices/new"]}>
      <Routes><Route path="/c/:alias/supplier-invoices/new" element={<SupplierInvoiceForm />} /></Routes>
    </MemoryRouter>);

    const input = await screen.findByLabelText("Invoice file");
    await user.upload(input, new File(["%PDF-1.4 fake"], "bill.pdf", { type: "application/pdf" }));
    expect(await screen.findByDisplayValue("BB-1042")).toBeInTheDocument();
    expect(screen.getByDisplayValue("2026-11-28")).toBeInTheDocument();
    expect(screen.getByText(/matched to PO-00007/)).toBeInTheDocument();
    expect(screen.getByText(/unsure about: due_date/)).toBeInTheDocument();
    expect(screen.getByLabelText("Include Espresso beans 1kg")).toBeChecked();
    expect(screen.getByLabelText("Include Paper cups")).not.toBeChecked();  // not on the bill
    expect(screen.getByLabelText("Espresso beans 1kg billed quantity")).toHaveValue(8);
    const sent = calls.find((c) => c.path === "/agents/documents/read")!.body;
    expect(sent.company).toBe("ember");
    expect(sent.content_type).toBe("application/pdf");
    expect(atob(sent.data_base64)).toBe("%PDF-1.4 fake");
    expect(calls.some((c) => c.method === "POST" && c.path.endsWith("/supplier-invoices"))).toBe(false);
  });
});
