# Document inbox: orders and bills by email or file

Open **Document inbox** under AI agents. It shows orders and bills that arrived by email or were uploaded, read by the
Document agent into drafts.

- **By email:** customers send purchase orders to `orders@<company>.supplysense.test`; suppliers send bills to
  `invoices@<company>.supplysense.test`. Click **Check email** to read new mail (PDFs and photos attached).
- **Upload:** choose what the file is (sales order, purchase order or supplier invoice) and pick a PDF. For many orders
  at once, upload an Excel (.xlsx) list with one row per line and the columns customer or supplier, reference, sku,
  description, quantity, unit, unit_price. Rows with the same partner and reference become one order.
- The agent finds the partner, catalogue products and, for bills, the purchase order. Warnings show what it could not
  match. Partners must exist under Partners first.
- **Nothing is created until a person approves.** Approve creates the sales order, purchase order (as a draft) or
  supplier invoice with your own permissions; Reject discards the draft. Email can be faked, so an agent never turns
  mail into an order by itself.
- Who: sales people handle customer orders, buyers handle purchase orders, AP handles supplier bills; owners and
  admins handle all three.
- Photos and scanned PDFs need the cloud model (switched on by the platform admin and the company owner); the local
  model reads PDFs that contain text.
