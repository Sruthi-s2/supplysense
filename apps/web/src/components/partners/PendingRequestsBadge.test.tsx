import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CONNECTIONS_CHANGED } from "@/components/partners/ConnectionRequests";
import { PendingRequestsBadge } from "@/components/partners/PendingRequestsBadge";

const request = (id: string, direction: string, status = "pending") => ({
  id, direction, status, other_company: { alias: id, name: id }, other_is_customer: true,
  other_is_supplier: false, message: null, created_at: "2026-12-01T10:00:00Z",
});

function serve(requests: unknown[]) {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(requests), { status: 200 })));
}

function renderBadge() {
  return render(<MemoryRouter><PendingRequestsBadge alias="corner" /></MemoryRouter>);
}

afterEach(() => vi.unstubAllGlobals());

describe("Partners menu badge", () => {
  it("counts only received requests that are still waiting", async () => {
    serve([request("a", "incoming"), request("b", "incoming"), request("c", "outgoing"), request("d", "incoming", "accepted")]);
    renderBadge();
    expect(await screen.findByLabelText("2 connection requests waiting")).toHaveTextContent("2");
  });

  it("shows nothing when no request waits, and updates after an answer", async () => {
    serve([request("a", "incoming")]);
    renderBadge();
    expect(await screen.findByLabelText("1 connection request waiting")).toBeInTheDocument();
    serve([request("a", "incoming", "accepted")]);
    window.dispatchEvent(new Event(CONNECTIONS_CHANGED));
    await waitFor(() => expect(screen.queryByLabelText(/connection request/)).not.toBeInTheDocument());
  });

  it("stays quiet when the server fails", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 500 })));
    const { container } = renderBadge();
    await waitFor(() => expect(vi.mocked(fetch)).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });
});
