# Late-payment risk

On Collections, each open invoice can show a late risk (low, medium, high) with a reason, such as "usually pays 12 days
after the due date". It is the chance of being paid more than 7 days late, predicted by a model trained only on this
company's own customers' payment history (logistic regression, trained in a notebook). It is a guide for who to chase
first; nothing happens automatically. Small companies with little history get no prediction. In the demo data the
payments are simulated, so the risk reflects simulated behaviour.
