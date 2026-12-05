"""PostgreSQL cuts names longer than 63 characters, which would make models and migrations disagree."""

import app.modules.companies.models  # noqa: F401
import app.modules.partners.models  # noqa: F401
import app.modules.purchasing.models  # noqa: F401
import app.modules.sales.models  # noqa: F401
import app.modules.payables.models  # noqa: F401
import app.modules.disputes.models  # noqa: F401
import app.modules.collections.models  # noqa: F401
import app.modules.catalogue.models  # noqa: F401
import app.modules.partner_api.models  # noqa: F401
from app.shared.models import Base


def test_every_constraint_and_index_name_fits_postgresql():
    too_long = []
    for table in Base.metadata.tables.values():
        names = [c.name for c in table.constraints] + [i.name for i in table.indexes]
        too_long += [f"{table.fullname}: {name}" for name in names if name and len(str(name)) > 63]
    assert too_long == []
