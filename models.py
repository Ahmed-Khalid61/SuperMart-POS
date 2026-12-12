"""Small domain models shared by the UI, business logic, and database."""

from dataclasses import dataclass
from datetime import date

from exceptions import ExpiredProductError, InsufficientStockError, ValidationError


@dataclass(frozen=True)
class Product:
    sku: str
    name: str
    category: str
    price: float
    stock: int
    expiry_date: str | None = None


@dataclass(frozen=True)
class User:
    username: str
    name: str
    role: str


@dataclass(frozen=True)
class CartItem:
    sku: str
    quantity: int
    name: str = ""
    price: float = 0.0

    @property
    def total(self):
        return round(self.price * self.quantity, 2)


@dataclass(frozen=True)
class SaleItem(CartItem):
    sale_id: int = 0


@dataclass(frozen=True)
class Invoice:
    id: int
    created_at: str
    cashier: str
    method: str
    items: list[CartItem]
    subtotal: float
    discount: float
    tax: float
    total: float
    cash_received: float | None = None
    change: float = 0.0
    receipt_pdf: str | None = None
    receipt_error: str | None = None


@dataclass(frozen=True)
class DailySummary:
    sales: float = 0.0
    transactions: int = 0
    items: int = 0
    average: float = 0.0


class Cart:
    def __init__(self):
        self.quantities = {}

    def add(self, product):
        self._check_product(product)
        quantity = self.quantities.get(product.sku, 0) + 1
        if quantity > product.stock:
            raise InsufficientStockError(f"Only {product.stock} in stock.")
        self.quantities[product.sku] = quantity

    def set_quantity(self, product, quantity):
        self._check_product(product)
        if quantity < 1:
            raise ValidationError("Quantity must be at least 1.")
        if quantity > product.stock:
            raise InsufficientStockError(f"Only {product.stock} in stock.")
        self.quantities[product.sku] = quantity

    @staticmethod
    def _check_product(product):
        if product.expiry_date and product.expiry_date < date.today().isoformat():
            raise ExpiredProductError(f"{product.name} has expired.")

    def remove(self, sku):
        self.quantities.pop(sku, None)

    def clear(self):
        self.quantities.clear()

    def items(self):
        return [CartItem(sku, quantity) for sku, quantity in self.quantities.items()]

    def __bool__(self):
        return bool(self.quantities)
