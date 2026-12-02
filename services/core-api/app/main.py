"""Entry point of the SupplySense core API."""

from fastapi import FastAPI

from app.config import settings
from app.modules.catalogue.api import router as catalogue_router
from app.modules.collections.api import router as collections_router
from app.modules.companies.api import router as companies_router
from app.modules.disputes.api import router as disputes_router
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
