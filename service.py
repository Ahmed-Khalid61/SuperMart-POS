"""Business rules and application use cases between the UI and SQLite."""

import hashlib
import hmac
import sqlite3
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path

from analytics import calculate_invoice
from data import USERS
from exceptions import (AuthenticationError, DuplicateRecordError, ExpiredProductError,
                        InsufficientStockError, NotFoundError, ValidationError)
from models import CartItem, Invoice, Product, SaleItem, User
from receipt_pdf import build_invoice_pdf
from utils import money


ROLES = {"manager", "warehouse", "cashier"}


def _hash(password):
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


class FreshMartService:
    def __init__(self, database):
        self.db = database
        if not self.db.select_users():
            for username, name, role, password in USERS:
                self.db.insert_user(username, name, role, _hash(password))

    @property
    def reports_dir(self):
        return self.db.path.parent / "reports"

    def close(self):
        self.db.close()

    def authenticate(self, username, password):
        row = self.db.select_user(username.strip().lower())
        if not row or not hmac.compare_digest(row["password_hash"], _hash(password)):
            raise AuthenticationError("Wrong username or password.")
        return User(row["username"], row["name"], row["role"])

    def get_users(self):
        return [User(row["username"], row["name"], row["role"]) for row in self.db.select_users()]

    def add_user(self, username, name, role, password):
        username, name, role = username.strip().lower(), name.strip(), role.strip().lower()
        if not username or not name or role not in ROLES or len(password) < 4:
            raise ValidationError("Enter a name, username, valid role, and password of at least 4 characters.")
        try:
            self.db.insert_user(username, name, role, _hash(password))
        except sqlite3.IntegrityError as error:
            raise DuplicateRecordError("That username already exists.") from error

    def reset_password(self, username, password):
        if len(password) < 4:
            raise ValidationError("Password must have at least 4 characters.")
        if not self.db.update_password(username.lower(), _hash(password)):
            raise NotFoundError("User not found.")

    def delete_user(self, username):
        user = self.db.select_user(username)
        if not user:
            raise NotFoundError("User not found.")
        if user["role"] == "manager" and sum(u.role == "manager" for u in self.get_users()) < 2:
            raise ValidationError("Keep at least one manager account.")
        self.db.delete_user(username)

    @staticmethod
    def _product(row):
        return Product(**dict(row)) if row else None

    def get_products(self, search=""):
        return [self._product(row) for row in self.db.select_products(search.strip())]

    def get_product(self, sku):
        return self._product(self.db.select_product(sku.strip().upper()))

    @staticmethod
    def _expiry(value):
        if value in (None, ""):
            return None
        try:
            return datetime.strptime(value.strip(), "%Y-%m-%d").date().isoformat()
        except (AttributeError, ValueError) as error:
            raise ValidationError("Use the expiration date format YYYY-MM-DD.") from error

    def add_product(self, sku, name, category, price, stock, username, expiry_date=None):
        sku, name = sku.strip().upper(), name.strip()
        if not sku or not name or float(price) < 0 or int(stock) < 0:
            raise ValidationError("Enter a SKU, product name, non-negative price, and stock.")
        product = Product(sku, name, category.strip() or "General", float(price), int(stock), self._expiry(expiry_date))
        try:
            self.db.insert_product(product.sku, product.name, product.category, product.price,
                                    product.stock, product.expiry_date, username,
                                    datetime.now().isoformat(timespec="seconds"))
        except sqlite3.IntegrityError as error:
            raise DuplicateRecordError("That product SKU already exists.") from error

    def change_stock(self, sku, delta, reason, username):
        product = self.get_product(sku)
        if not product:
            raise NotFoundError("Product not found.")
        if product.stock + int(delta) < 0:
            raise InsufficientStockError("Stock cannot be less than zero.")
        if delta:
            changed = self.db.update_stock(product.sku, int(delta), reason, username,
                                        datetime.now().isoformat(timespec="seconds"))
            if not changed:
                raise NotFoundError("Product not found.")

    def set_stock(self, sku, quantity, username):
        product = self.get_product(sku)
        if not product:
            raise NotFoundError("Product not found.")
        quantity = int(quantity)
        if quantity < 0:
            raise ValidationError("Stock cannot be less than zero.")
        self.change_stock(product.sku, quantity - product.stock, "stock adjustment", username)

    def set_price(self, sku, price):
        price = float(price)
        if price < 0:
            raise ValidationError("Price cannot be negative.")
        if not self.db.update_price(sku.strip().upper(), price):
            raise NotFoundError("Product not found.")

    def set_expiry_date(self, sku, expiry_date):
        if not self.db.update_expiry(sku.strip().upper(), self._expiry(expiry_date)):
            raise NotFoundError("Product not found.")

    def get_movements(self, limit=12):
        return [dict(row) for row in self.db.select_movements(limit)]

    def preview_invoice(self, cart_items, discount_percent=0):
        try:
            discount_percent = float(discount_percent or 0)
        except (TypeError, ValueError) as error:
            raise ValidationError("Enter a valid discount percentage.") from error
        lines = []
        for item in cart_items:
            product = self.get_product(item.sku)
            if not product:
                raise NotFoundError(f"Product {item.sku} no longer exists.")
            if product.expiry_date and product.expiry_date < date.today().isoformat():
                raise ExpiredProductError(f"{product.name} has expired and cannot be sold.")
            if item.quantity < 1:
                raise ValidationError("Quantity must be at least 1.")
            if item.quantity > product.stock:
                raise InsufficientStockError(f"Not enough stock for {product.name}.")
            lines.append(CartItem(product.sku, item.quantity, product.name, product.price))
        return calculate_invoice(lines, discount_percent)

    def record_sale(self, cart_items, method, discount_percent, username, cash_received=None):
        if not cart_items:
            raise ValidationError("The cart is empty.")
        if method not in ("Cash", "Card"):
            raise ValidationError("Choose Cash or Card.")
        invoice = self.preview_invoice(cart_items, discount_percent)
        if method == "Cash":
            if cash_received is None or float(cash_received) < invoice.total:
                raise ValidationError("Cash received must cover the invoice total.")
            cash_received = float(cash_received)
            change = round(cash_received - invoice.total, 2)
        else:
            cash_received, change = None, 0.0
        invoice = replace(invoice, cashier=username, method=method,
                            cash_received=cash_received, change=change)
        try:
            item_rows = [(item.sku, item.name, item.price, item.quantity) for item in invoice.items]
            sale_id = self.db.insert_sale(invoice.created_at, invoice.cashier, invoice.method,
                                            invoice.subtotal, invoice.discount, invoice.tax, invoice.total,
                                            invoice.cash_received, invoice.change, item_rows)
            invoice = replace(invoice, id=sale_id)
        except sqlite3.IntegrityError as error:
            raise InsufficientStockError("Stock changed while checkout was in progress. Refresh and try again.") from error
        try:
            return replace(invoice, receipt_pdf=str(self.write_receipt(invoice)))
        except Exception as error:
            return replace(invoice, receipt_error=str(error))

    def write_receipt(self, invoice):
        folder = self.db.path.parent / "receipts"
        folder.mkdir(exist_ok=True)
        path = folder / f"receipt_{invoice.id:06d}.txt"
        lines = ["=" * 38, "              FRESHMART", "             SALES RECEIPT",
                 "=" * 38, f"Receipt #: {invoice.id}", f"Date: {invoice.created_at}",
                 f"Cashier: {invoice.cashier}", "-" * 34]
        lines.extend(f"{i.name} x{i.quantity} @ {money(i.price)}  {money(i.total)}" for i in invoice.items)
        lines += ["-" * 34, f"Subtotal: {money(invoice.subtotal)}",
                    f"Discount: -{money(invoice.discount)}", f"Tax (14%): {money(invoice.tax)}",
                    f"TOTAL: {money(invoice.total)}", f"Payment: {invoice.method}"]
        if invoice.cash_received is not None:
            lines += [f"Cash received: {money(invoice.cash_received)}", f"Change: {money(invoice.change)}"]
        lines.append("=" * 38)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return build_invoice_pdf(invoice, folder / f"receipt_{invoice.id:06d}.pdf")

    @staticmethod
    def _invoice(row):
        return Invoice(row["id"], row["created_at"], row["cashier"], row["method"], [],
                        row["subtotal"], row["discount"], row["tax"], row["total"],
                        row["cash_received"], row["change_amount"])

    def get_sales(self, limit=1000):
        return [self._invoice(row) for row in self.db.select_sales(limit)]

    def get_sale_items(self):
        return [SaleItem(row["sku"], row["quantity"], row["name"], row["price"], row["sale_id"])
                for row in self.db.select_sale_items()]
