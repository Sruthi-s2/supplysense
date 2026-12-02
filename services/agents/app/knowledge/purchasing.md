# Purchase orders (buying)

A purchase order (PO) moves: draft → pending approval → approved → sent → partially received → received, or cancelled.
A buyer creates a draft and submits it. Orders above the buyer's approval limit (role setting buyer / po_approval_limit,
default 1,000) need an owner or admin to approve; owners and admins never need approval. Sending a PO to a connected
supplier delivers it straight into the supplier's sales orders, and the PO then shows the supplier's progress
("Supplier: accepted / shipped / invoiced"). When goods arrive, record a delivery (goods receipt): you can receive
part of an order, never more than is still open. A sent PO can be cancelled only before anything is received and,
for a connected supplier, only before the supplier has shipped.
