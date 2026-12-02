# Collections and payment reminders

Collections lists every issued customer invoice that is not fully paid: amount still owed (total minus credit minus
payments), days overdue and aging buckets (not due, 1–7, 8–14, 15–30, over 30 days). Reminders go out 3 days before the
due date, on the due date, and 7, 14 and 30 days after it, each stage once per invoice; a run sends only the latest
stage reached (missed stages are skipped). AR, owners and admins click "Send due reminders"; a daily job does the same.
Reminders are emailed to the customer's contact address and recorded on the invoice. Payments from offline customers
are recorded on the invoice (partial or full); connected customers' payments arrive through SupplySense, possibly
less than billed because they pay only what they received.
