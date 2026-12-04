import { describe, expect, it } from "vitest";

import { navigationFor } from "@/components/navigation";

const titles = (roles: string[]) => navigationFor(roles).flatMap((g) => g.items.map((i) => i.title));

describe("Menu by role", () => {
  it("shows an AP person only the money-out pages", () => {
    expect(titles(["ap"])).toEqual(["Home", "Agent Studio", "Document inbox", "Purchase orders", "Supplier invoices", "Matching", "Disputes"]);
  });

  it("shows sales people selling pages and the catalogue, and no team page", () => {
    expect(titles(["sales"])).toEqual(["Home", "Agent Studio", "Document inbox", "Sales orders", "Customer invoices", "Catalogue & stock"]);
  });

  it("shows owners, admins and viewers every page", () => {
    for (const role of ["owner", "admin", "viewer"]) expect(titles([role])).toContain("Team & roles");
    expect(titles(["viewer"])).toHaveLength(13);
  });
});
