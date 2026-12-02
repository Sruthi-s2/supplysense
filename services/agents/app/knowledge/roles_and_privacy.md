# Roles, companies and privacy

Roles per company: owner, admin, ar (accounts receivable), ap (accounts payable), buyer, sales, viewer. Each company sees
only its own data (row-level security in the database). Connected companies share only the documents between them
(a PO becomes the supplier's sales order; an invoice becomes the customer's supplier invoice; disputes are shared).
The AI agents (a supervisor with Collections, Payables, Procurement and Sales agents) work with the asking person's
own permissions: they cannot see or do anything that person could not. They run on a local model (Qwen) by default;
a cloud model is used only if the platform admin has made it available and the company owner has opted in. Agents
never change anything by themselves: when one wants to act (send reminders, record a payment, approve an invoice,
raise a dispute, accept an order, draft a purchase order) it asks for approval, and acts only after a person approves.
