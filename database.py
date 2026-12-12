"""SQLite access and text receipt storage."""

import hashlib
import sqlite3
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path

from analytics import calculate_invoice
from data import PRODUCTS, USERS
from exceptions import (AuthenticationError, DuplicateRecordError,
                        ExpiredProductError, InsufficientStockError,
                        NotFoundError, ValidationError)
from models import CartItem, Invoice, Product, SaleItem, User
from receipt_pdf import build_invoice_pdf
from utils import money


DB_PATH = Path(__file__).with_name("supermarket.db")
ROLES = {"manager", "warehouse", "cashier"}


def _hash(password):
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def _product(row):
    return Product(**dict(row)) if row else None


def _user(row):
    return User(**dict(row)) if row else None


class Database:
    def __init__(self, path=DB_PATH):
        self.path = Path(path)
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys=ON")
        self._schema()
        self._seed()
        (self.path.parent / "receipts").mkdir(exist_ok=True)
        (self.path.parent / "reports").mkdir(exist_ok=True)

    def _schema(self):
        self.connection.executescript("""
            CREATE TABLE IF NOT EXISTS products(sku TEXT PRIMARY KEY,name TEXT NOT NULL,
                category TEXT NOT NULL,price REAL NOT NULL CHECK(price>=0),stock INTEGER NOT NULL CHECK(stock>=0),
                expiry_date TEXT);
            CREATE TABLE IF NOT EXISTS users(username TEXT PRIMARY KEY,name TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('manager','warehouse','cashier')),password_hash TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS sales(id INTEGER PRIMARY KEY AUTOINCREMENT,created_at TEXT NOT NULL,
                cashier TEXT NOT NULL,method TEXT NOT NULL CHECK(method IN ('Cash','Card')),
                subtotal REAL NOT NULL,discount REAL NOT NULL,tax REAL NOT NULL,total REAL NOT NULL,
                cash_received REAL,change_amount REAL NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS sale_items(id INTEGER PRIMARY KEY AUTOINCREMENT,
                sale_id INTEGER NOT NULL REFERENCES sales(id) ON DELETE CASCADE,sku TEXT NOT NULL,
                name TEXT NOT NULL,price REAL NOT NULL,quantity INTEGER NOT NULL CHECK(quantity>0));
            CREATE TABLE IF NOT EXISTS stock_movements(id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,sku TEXT NOT NULL,quantity_change INTEGER NOT NULL,
                reason TEXT NOT NULL,username TEXT NOT NULL);
        """)
        self._migrate()
        self.connection.commit()

    def _migrate(self):
        columns = lambda table: {r[1] for r in self.connection.execute(f"PRAGMA table_info({table})")}
        if "expiry_date" not in columns("products"):
            self.connection.execute("ALTER TABLE products ADD COLUMN expiry_date TEXT")
        sales = columns("sales")
        if "cash_received" not in sales:
            self.connection.execute("ALTER TABLE sales ADD COLUMN cash_received REAL")
        if "change_amount" not in sales:
            self.connection.execute("ALTER TABLE sales ADD COLUMN change_amount REAL NOT NULL DEFAULT 0")

    def _seed(self):
        with self.connection:
            if not self.connection.execute("SELECT 1 FROM products LIMIT 1").fetchone():
                self.connection.executemany(
                    "INSERT INTO products(sku,name,category,price,stock,expiry_date) VALUES(?,?,?,?,?,?)", PRODUCTS)
            if not self.connection.execute("SELECT 1 FROM users LIMIT 1").fetchone():
                self.connection.executemany("INSERT INTO users VALUES(?,?,?,?)",
                                            [(u, n, r, _hash(p)) for u, n, r, p in USERS])

    def close(self):
        self.connection.close()

    def authenticate(self, username, password):
        user = self.connection.execute(
            "SELECT username,name,role FROM users WHERE username=? AND password_hash=?",
            (username.strip().lower(), _hash(password)),
        ).fetchone()
        if not user:
            raise AuthenticationError("Wrong username or password.")
        return _user(user)

    def get_products(self, search=""):
        term = f"%{search.strip()}%"
        rows = self.connection.execute(
            "SELECT sku,name,category,price,stock,expiry_date FROM products WHERE ?='' OR sku LIKE ? OR name LIKE ? OR category LIKE ? ORDER BY name COLLATE NOCASE",
            (search.strip(), term, term, term),
        )
        return [_product(row) for row in rows]

    def get_product(self, sku):
        row = self.connection.execute(
            "SELECT sku,name,category,price,stock,expiry_date FROM products WHERE sku=?", (sku.strip().upper(),)
        ).fetchone()
        return _product(row)

    def add_product(self, sku, name, category, price, stock, username, expiry_date=None):
        sku, name = sku.strip().upper(), name.strip()
        if not sku or not name or price < 0 or stock < 0:
            raise ValidationError("Enter a SKU, product name, non-negative price, and stock.")
        expiry_date = self._validate_expiry(expiry_date)
        try:
            with self.connection:
                self.connection.execute(
                    "INSERT INTO products(sku,name,category,price,stock,expiry_date) VALUES(?,?,?,?,?,?)",
                    (sku, name, category.strip() or "General", float(price), int(stock), expiry_date))
                if stock:
                    self._movement(sku, int(stock), "opening stock", username)
        except sqlite3.IntegrityError as error:
            raise DuplicateRecordError("That product SKU already exists.") from error

    def change_stock(self, sku, delta, reason, username):
        with self.connection:
            row = self.connection.execute("SELECT stock FROM products WHERE sku=?", (sku.upper(),)).fetchone()
            if not row:
                raise NotFoundError("Product not found.")
            new_stock = row["stock"] + int(delta)
            if new_stock < 0:
                raise InsufficientStockError("Stock cannot be less than zero.")
            self.connection.execute("UPDATE products SET stock=? WHERE sku=?", (new_stock, sku.upper()))
            if delta:
                self._movement(sku.upper(), int(delta), reason, username)

    def set_stock(self, sku, quantity, username):
        product = self.get_product(sku)
        if not product:
            raise NotFoundError("Product not found.")
        self.change_stock(sku, quantity - product.stock, "stock adjustment", username)

    def set_price(self, sku, price):
        if price < 0:
            raise ValidationError("Price cannot be negative.")
        with self.connection:
            cursor = self.connection.execute("UPDATE products SET price=? WHERE sku=?", (price, sku.upper()))
            if not cursor.rowcount:
                raise NotFoundError("Product not found.")

    @staticmethod
    def _validate_expiry(value):
        if value in (None, ""):
            return None
        try:
            return datetime.strptime(value.strip(), "%Y-%m-%d").date().isoformat()
        except (AttributeError, ValueError) as error:
            raise ValidationError("Use the expiration date format YYYY-MM-DD.") from error

    def set_expiry_date(self, sku, expiry_date):
        expiry_date = self._validate_expiry(expiry_date)
        with self.connection:
            cursor = self.connection.execute("UPDATE products SET expiry_date=? WHERE sku=?",
                                             (expiry_date, sku.strip().upper()))
            if not cursor.rowcount:
                raise NotFoundError("Product not found.")

    def _movement(self, sku, quantity, reason, username):
        self.connection.execute("INSERT INTO stock_movements(created_at,sku,quantity_change,reason,username) VALUES(?,?,?,?,?)",
            (datetime.now().isoformat(timespec="seconds"), sku, quantity, reason, username))

    def get_movements(self, limit=12):
        return self.connection.execute("SELECT * FROM stock_movements ORDER BY id DESC LIMIT ?", (limit,)).fetchall()

    def record_sale(self, cart_items, method, discount_percent, username, cash_received=None):
        if not cart_items:
            raise ValidationError("The cart is empty.")
        if method not in ("Cash", "Card"):
            raise ValidationError("Choose Cash or Card.")
        lines = []
        with self.connection:
            for item in cart_items:
                sku = item.sku if isinstance(item, CartItem) else item["sku"]
                quantity = item.quantity if isinstance(item, CartItem) else int(item["quantity"])
                product = self.get_product(sku)
                if not product:
                    raise NotFoundError(f"Product {sku} no longer exists.")
                if product.expiry_date and product.expiry_date < date.today().isoformat():
                    raise ExpiredProductError(f"{product.name} has expired and cannot be sold.")
                if quantity < 1:
                    raise ValidationError("Quantity must be at least 1.")
                if quantity > product.stock:
                    raise InsufficientStockError(f"Not enough stock for {product.name}.")
                lines.append(CartItem(product.sku, quantity, product.name, product.price))
            invoice = calculate_invoice(lines, discount_percent)
            if method == "Cash":
                if cash_received is None or cash_received < invoice.total:
                    raise ValidationError("Cash received must cover the invoice total.")
                change = round(cash_received - invoice.total, 2)
            else:
                cash_received, change = None, 0.0
            created_at = invoice.created_at
            cursor = self.connection.execute(
                "INSERT INTO sales(created_at,cashier,method,subtotal,discount,tax,total,cash_received,change_amount) VALUES(?,?,?,?,?,?,?,?,?)",
                (created_at, username, method, invoice.subtotal, invoice.discount, invoice.tax,
                 invoice.total, cash_received, change))
            invoice_id = cursor.lastrowid
            for item in lines:
                self.connection.execute("INSERT INTO sale_items(sale_id,sku,name,price,quantity) VALUES(?,?,?,?,?)",
                    (invoice_id, item.sku, item.name, item.price, item.quantity))
                self.connection.execute("UPDATE products SET stock=stock-? WHERE sku=?", (item.quantity, item.sku))
                self._movement(item.sku, -item.quantity, "sale", username)
        invoice = Invoice(invoice_id, created_at, username, method, lines, invoice.subtotal,
                          invoice.discount, invoice.tax, invoice.total, cash_received, change)
        try:
            return replace(invoice, receipt_pdf=str(self.write_receipt(invoice)))
        except Exception as error:
            return replace(invoice, receipt_error=str(error))

    def write_receipt(self, invoice):
        folder = self.path.parent / "receipts"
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

    def get_sales(self, limit=1000):
        rows = self.connection.execute("SELECT * FROM sales ORDER BY id DESC LIMIT ?", (limit,))
        return [Invoice(r["id"], r["created_at"], r["cashier"], r["method"], [],
                        r["subtotal"], r["discount"], r["tax"], r["total"],
                        r["cash_received"], r["change_amount"]) for r in rows]

    def get_sale_items(self):
        return [SaleItem(r["sku"], r["quantity"], r["name"], r["price"], r["sale_id"])
                for r in self.connection.execute("SELECT sale_id,sku,name,price,quantity FROM sale_items")]

    def get_users(self):
        return [_user(r) for r in self.connection.execute("SELECT username,name,role FROM users ORDER BY username")]

    def add_user(self, username, name, role, password):
        username = username.strip().lower()
        if not username or not name.strip() or role not in {"manager", "warehouse", "cashier"} or len(password) < 4:
            raise ValidationError("Enter a name, username, valid role, and password of at least 4 characters.")
        try:
            with self.connection:
                self.connection.execute("INSERT INTO users VALUES(?,?,?,?)",
                    (username, name.strip(), role, _hash(password)))
        except sqlite3.IntegrityError as error:
            raise DuplicateRecordError("That username already exists.") from error

    def reset_password(self, username, password):
        if len(password) < 4:
            raise ValidationError("Password must have at least 4 characters.")
        with self.connection:
            cursor = self.connection.execute("UPDATE users SET password_hash=? WHERE username=?",
                (_hash(password), username.lower()))
            if not cursor.rowcount:
                raise NotFoundError("User not found.")

    def delete_user(self, username):
        with self.connection:
            row = self.connection.execute("SELECT role FROM users WHERE username=?", (username,)).fetchone()
            if not row:
                raise NotFoundError("User not found.")
            if row["role"] == "manager" and self.connection.execute(
                    "SELECT COUNT(*) FROM users WHERE role='manager'").fetchone()[0] < 2:
                raise ValidationError("Keep at least one manager account.")
            self.connection.execute("DELETE FROM users WHERE username=?", (username,))
