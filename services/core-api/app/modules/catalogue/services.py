"""Business rules of the catalogue module.

Everyone in the company can see the catalogue; buyers, sales, owners and admins can add and change products.
A product is never deleted (orders refer to it): it is made inactive instead, and inactive products cannot be put
on new orders.
"""

import uuid

from fastapi import HTTPException, status
from sqlalchemy import func, insert, or_, select, update
from sqlalchemy.exc import IntegrityError

from app.modules.catalogue.models import Product
from app.modules.catalogue.schemas import ProductIn, ProductOut, ProductUpdate, StockCountIn
from app.shared.auth import CompanyContext

MANAGE_ROLES = ("buyer", "sales", "owner", "admin")
PRODUCT = Product.__table__.c


def _out(row) -> ProductOut:
    low = row.reorder_level is not None and row.stock_on_hand <= row.reorder_level
    return ProductOut.model_validate({**row._mapping, "low_stock": low})


def list_products(company: CompanyContext, search: str | None, include_inactive: bool) -> list[ProductOut]:
    query = select(*PRODUCT).order_by(Product.name)
    if not include_inactive:
        query = query.where(Product.active.is_(True))
    if search:
        pattern = f"%{search.strip()}%"
        query = query.where(or_(Product.sku.ilike(pattern), Product.name.ilike(pattern)))
    return [_out(row) for row in company.connection.execute(query).all()]


def get_product(company: CompanyContext, product_id: uuid.UUID) -> ProductOut:
    row = company.connection.execute(select(*PRODUCT).where(Product.id == product_id)).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found")
    return _out(row)


def create_product(company: CompanyContext, data: ProductIn) -> ProductOut:
    company.require_role(*MANAGE_ROLES)
    savepoint = company.connection.begin_nested()
    try:
        row = company.connection.execute(insert(Product).values(
            company_id=company.company_id, **data.model_dump()).returning(*PRODUCT)).one()
        savepoint.commit()
    except IntegrityError:
        savepoint.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, f"There is already a product with SKU {data.sku}") from None
    return _out(row)


def update_product(company: CompanyContext, product_id: uuid.UUID, data: ProductUpdate) -> ProductOut:
    company.require_role(*MANAGE_ROLES)
    get_product(company, product_id)
    values = data.model_dump(exclude_unset=True)
    if values:
        company.connection.execute(update(Product).where(Product.id == product_id).values(**values, updated_at=func.now()))
    return get_product(company, product_id)


def count_stock(company: CompanyContext, product_id: uuid.UUID, data: StockCountIn) -> ProductOut:
    company.require_role(*MANAGE_ROLES)
    get_product(company, product_id)
    company.connection.execute(update(Product).where(Product.id == product_id)
                               .values(stock_on_hand=data.on_hand, updated_at=func.now()))
    return get_product(company, product_id)
