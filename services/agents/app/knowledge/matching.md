# Supplier invoices and three-way matching

Every supplier invoice is matched three ways: what was ordered (the PO price), what arrived (deliveries) and what is
billed. Rules: only quantity that was received, and not already billed on another invoice, is payable; a unit price up
to 2 % above the PO price is accepted (role setting ap / price_tolerance_percent). Above that, the line is a
"price too high" exception and the payable amount uses the PO price. Line results: matched, not received (billed for
more than arrived), price too high, not on PO. An invoice with any exception has status "exception" and needs a
person: record the missing delivery (it is matched again by itself), raise a dispute, or reject it. Approving pays
only the payable amount, never more than was received. Approvals above the AP payment limit (ap /
payment_approval_limit, default 1,000) need an owner or admin. The "Matching" page lists the exceptions.
