# Services

Backend services written in Python with FastAPI. Each service owns one business area and scales on its own.

| Service | Responsibility |
| --- | --- |
| identity-bridge | Turns the browser session into short-lived tokens for internal services |
| tenants | Companies, users, roles, plans and partner invitations |
| partners | Customers, suppliers, payment terms, credit limits |
| catalogue | Products, prices, stock |
| purchasing | Purchase orders, goods receipt, supplier invoices, matching, bill payment (procure-to-pay) |
| sales | Sales orders, shipping, invoices, incoming payments (order-to-cash) |
| disputes | Mismatches raised and settled between buyer and seller |
| collections | Overdue invoices, reminders, follow-up plans |

Every request carries the company (tenant) identity, and every query is scoped to that company.
