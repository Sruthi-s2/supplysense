"""Business modules (ADR 0004). Each module is a package with the same layers:

    api.py           endpoints
    schemas.py       request and response shapes (Pydantic)
    services.py      business rules
    repositories.py  database access
    models.py        table definitions, in the module's own database schema
    public.py        the only functions other modules may call

Modules are added one at a time, starting with companies.
"""
