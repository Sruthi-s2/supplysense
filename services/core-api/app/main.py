"""Entry point of the SupplySense core API."""

from fastapi import FastAPI, Request
from starlette.concurrency import run_in_threadpool

from app.config import settings
from app.modules.catalogue.api import router as catalogue_router
from app.modules.collections.api import router as collections_router
from app.modules.companies.api import router as companies_router
from app.modules.disputes.api import router as disputes_router
from app.modules.partner_api import audit as partner_api_audit
from app.modules.partner_api.api import keys_router as partner_api_keys_router, partner_router
from app.modules.partners.api import connections_router, router as partners_router
from app.modules.payables.api import router as payables_router
from app.modules.purchasing.api import router as purchasing_router
from app.modules.sales.api import invoices_router, orders_router as sales_orders_router
from app.shared import health
from app.shared.metrics import instrument

app = FastAPI(title=settings.app_name, version=settings.version)
instrument(app, "core-api")

app.include_router(health.router)
app.include_router(companies_router)
app.include_router(partners_router)
app.include_router(connections_router)
app.include_router(purchasing_router)
app.include_router(sales_orders_router)
app.include_router(invoices_router)
app.include_router(payables_router)
app.include_router(disputes_router)
app.include_router(collections_router)
app.include_router(catalogue_router)
app.include_router(partner_api_keys_router)
app.include_router(partner_router)


@app.middleware("http")
async def audit_partner_api(request: Request, call_next):
    """Every call made with a valid partner API key is recorded (partner_api/audit.py), even a refused one."""
    response = await call_next(request)
    caller = getattr(request.state, "partner_api", None)
    if caller is not None:
        company_id, key_id, partner_id = caller
        await run_in_threadpool(partner_api_audit.record, company_id, key_id, partner_id, request.method,
                                request.url.path, response.status_code, request.headers.get("idempotency-key"))
    return response
