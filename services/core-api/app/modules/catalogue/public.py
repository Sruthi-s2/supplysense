"""What other modules may use from the catalogue module (ADR 0004, rule 2)."""

import uuid
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import Connection, func, select, update

from app.modules.catalogue.models import Product


@dataclass(frozen=True)
class ProductRef:
    id: uuid.UUID
    sku: str
    name: str
    unit: str
    unit_price: Decimal
    active: bool


_COLUMNS = (Product.id, Product.sku, Product.name, Product.unit, Product.unit_price, Product.active)


def get_product(connection: Connection, product_id: uuid.UUID) -> ProductRef | None:
    """A product of the current company (row-level security hides everyone else's)."""
    row = connection.execute(select(*_COLUMNS).where(Product.id == product_id)).first()
    return ProductRef(*row) if row else None


def find_by_sku(connection: Connection, sku: str) -> ProductRef | None:
    row = connection.execute(select(*_COLUMNS).where(Product.sku == sku)).first()
    return ProductRef(*row) if row else None


def check_products(connection: Connection, product_ids: set[uuid.UUID]) -> dict[uuid.UUID, ProductRef]:
    """The current company's products with these ids; raises ValueError if one is missing or inactive."""
    found = {}
    for product_id in product_ids:
        product = get_product(connection, product_id)
        if product is None or not product.active:
            raise ValueError("A line refers to a product that is not in your catalogue (or is inactive)")
        found[product_id] = product
    return found


def change_stock(connection: Connection, changes: dict[uuid.UUID, Decimal]) -> None:
    """Add (received) or take away (shipped) stock for the current company's products."""
    for product_id, delta in changes.items():
        connection.execute(update(Product).where(Product.id == product_id)
                           .values(stock_on_hand=Product.stock_on_hand + delta, updated_at=func.now()))


def active_products(connection: Connection) -> list[ProductRef]:
    """The current company's products that can be ordered, by SKU (what a customer's system may pick from)."""
    rows = connection.execute(select(*_COLUMNS).where(Product.active.is_(True)).order_by(Product.sku)).all()
    return [ProductRef(*row) for row in rows]
