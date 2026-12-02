# Sales orders and customer invoices (selling)

A sales order (SO) moves: new → accepted (or rejected) → shipped → invoiced, or cancelled. Orders from connected
customers arrive by themselves as "new" when the customer sends its PO; the sales team accepts or rejects them (a
rejection needs a reason the customer sees). Orders from offline customers are typed in and start accepted. Shipping
sends the whole order and takes the products out of stock. AR then creates the invoice: draft → issued → paid, or
cancelled. Each order is invoiced once; cancelling an issued invoice reopens the order. The due date is the invoice
date plus the customer's payment terms. An issued invoice to a connected customer arrives in their supplier invoices.
