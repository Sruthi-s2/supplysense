"""Endpoints of the catalogue module. All of them pass the four company checks (company_context)."""

import uuid

from fastapi import APIRouter, Depends, Query, status

from app.modules.catalogue import services
from app.modules.catalogue.schemas import ProductIn, ProductOut, ProductUpdate, StockCountIn
from app.shared.auth import CompanyContext, company_context

router = APIRouter(prefix="/companies/{company_alias}/products", tags=["catalogue"])


@router.get("", response_model=list[ProductOut])
def list_products(
    q: str | None = Query(default=None, max_length=100, description="Search SKU and name"),
    include_inactive: bool = False,
    company: CompanyContext = Depends(company_context),
):
    return services.list_products(company, q, include_inactive)


@router.post("", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
def create_product(data: ProductIn, company: CompanyContext = Depends(company_context)):
    """Add a product (buyer, sales, owner or admin)."""
    return services.create_product(company, data)


@router.get("/{product_id}", response_model=ProductOut)
def get_product(product_id: uuid.UUID, company: CompanyContext = Depends(company_context)):
    return services.get_product(company, product_id)


@router.patch("/{product_id}", response_model=ProductOut)
def update_product(product_id: uuid.UUID, data: ProductUpdate, company: CompanyContext = Depends(company_context)):
    return services.update_product(company, product_id, data)


@router.post("/{product_id}/stock-count", response_model=ProductOut)
def count_stock(product_id: uuid.UUID, data: StockCountIn, company: CompanyContext = Depends(company_context)):
    """Record a stocktake: set stock on hand to what was counted."""
    return services.count_stock(company, product_id, data)
