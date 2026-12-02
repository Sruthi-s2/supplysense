# Roles, companies and privacy

Roles per company: owner, admin, ar (accounts receivable), ap (accounts payable), buyer, sales, viewer. Each company sees
only its own data (row-level security in the database). Connected companies share only the documents between them
(a PO becomes the supplier's sales order; an invoice becomes the customer's supplier invoice; disputes are shared).
The AI agents (a supervisor with Collections, Payables, Procurement and Sales agents) work with the asking person's
own permissions: they cannot see or do anything that person could not. They run on a local model (Qwen) by default;
a cloud model is used only if the platform admin has made it available and the company owner has opted in. Agents
never change anything by themselves: when one wants to act (send reminders, record a payment, approve an invoice,
raise a dispute, accept an order, draft a purchase order) it asks for approval, and acts only after a person approves.

# Agent Studio and workflows

The Agent Studio page has three tabs. Approvals: actions agents want to make, waiting for a person to approve or
reject. Workflows: agent runs that start by themselves once a day (morning collections, matching exceptions, low stock,
new customer orders); owners and admins switch them on, pick the time, or press Run now. Workflows only read data;
whatever they propose waits in Approvals and is made by the person who approves it, with that person's roles. Run
history: every run with a step-by-step trace of which agent did what.
