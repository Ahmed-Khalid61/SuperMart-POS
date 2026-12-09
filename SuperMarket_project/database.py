"""SQLite storage for FreshMart POS. The database file is created on first run."""

import hashlib
import sqlite3
from datetime import datetime
from pathlib import Path

from data import PRODUCTS, TAX_RATE, USERS


DATABASE_PATH = Path(__file__).resolve().with_name("freshmart.db")


def _password_hash(password):
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


class Database:
    def __init__(self, path=DATABASE_PATH):
        self.path = Path(path)
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        self._create_tables()
        self._seed_defaults()

    def _create_tables(self):
        self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS products (
                sku TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                category TEXT NOT NULL,
                price REAL NOT NULL CHECK(price >= 0),
                stock INTEGER NOT NULL CHECK(stock >= 0)
            );
            CREATE TABLE IF NOT EXISTS users (
                username TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('manager', 'warehouse', 'cashier')),
                password_hash TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sales (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                cashier TEXT NOT NULL,
                method TEXT NOT NULL CHECK(method IN ('Cash', 'Card')),
                subtotal REAL NOT NULL,
                discount REAL NOT NULL,
                tax REAL NOT NULL,
                total REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sale_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sale_id INTEGER NOT NULL REFERENCES sales(id) ON DELETE CASCADE,
                sku TEXT NOT NULL,
                name TEXT NOT NULL,
                price REAL NOT NULL,
                quantity INTEGER NOT NULL CHECK(quantity > 0)
            );
            CREATE TABLE IF NOT EXISTS stock_movements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                sku TEXT NOT NULL,
                quantity_change INTEGER NOT NULL,
                reason TEXT NOT NULL,
                username TEXT NOT NULL
            );
            """
        )
        self.connection.commit()

    def _seed_defaults(self):
        with self.connection:
            if self.connection.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0:
                self.connection.executemany(
                    "INSERT INTO products(sku, name, category, price, stock) VALUES (?, ?, ?, ?, ?)",
                    [(p["sku"], p["name"], p["category"], p["price"], p["stock"]) for p in PRODUCTS],
                )
            if self.connection.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
                self.connection.executemany(
                    "INSERT INTO users(username, name, role, password_hash) VALUES (?, ?, ?, ?)",
                    [(u["username"], u["name"], u["role"], _password_hash(u["password"])) for u in USERS],
                )

    def close(self):
        self.connection.close()

    def authenticate(self, username, password):
        return self.connection.execute(
            "SELECT username, name, role FROM users WHERE username = ? AND password_hash = ?",
            (username.strip().lower(), _password_hash(password)),
        ).fetchone()

    def get_products(self, search=""):
        term = f"%{search.strip()}%"
        return self.connection.execute(
            """SELECT sku, name, category, price, stock FROM products
               WHERE ? = '%%' OR sku LIKE ? OR name LIKE ? OR category LIKE ?
               ORDER BY name COLLATE NOCASE""",
            (term, term, term, term),
        ).fetchall()

    def get_product(self, sku):
        return self.connection.execute(
            "SELECT sku, name, category, price, stock FROM products WHERE sku = ?",
            (sku.strip().upper(),),
        ).fetchone()

    def add_product(self, sku, name, category, price, stock, username):
        sku = sku.strip().upper()
        with self.connection:
            self.connection.execute(
                "INSERT INTO products(sku, name, category, price, stock) VALUES (?, ?, ?, ?, ?)",
                (sku, name.strip(), category.strip() or "General", float(price), int(stock)),
            )
            if stock:
                self._add_movement(sku, int(stock), "opening stock", username)

    def change_stock(self, sku, delta, reason, username):
        sku = sku.strip().upper()
        with self.connection:
            row = self.connection.execute("SELECT stock FROM products WHERE sku = ?", (sku,)).fetchone()
            if row is None:
                raise ValueError("Product not found.")
            new_stock = row["stock"] + int(delta)
            if new_stock < 0:
                raise ValueError("Stock cannot be less than zero.")
            self.connection.execute("UPDATE products SET stock = ? WHERE sku = ?", (new_stock, sku))
            if delta:
                self._add_movement(sku, int(delta), reason, username)

    def set_stock(self, sku, stock, username):
        product = self.get_product(sku)
        if product is None:
            raise ValueError("Product not found.")
        self.change_stock(sku, int(stock) - product["stock"], "stock adjustment", username)

    def set_price(self, sku, price):
        if price < 0:
            raise ValueError("Price cannot be negative.")
        with self.connection:
            cursor = self.connection.execute(
                "UPDATE products SET price = ? WHERE sku = ?", (float(price), sku.strip().upper())
            )
            if cursor.rowcount == 0:
                raise ValueError("Product not found.")

    def _add_movement(self, sku, quantity_change, reason, username):
        self.connection.execute(
            "INSERT INTO stock_movements(created_at, sku, quantity_change, reason, username) VALUES (?, ?, ?, ?, ?)",
            (datetime.now().isoformat(timespec="seconds"), sku, quantity_change, reason, username),
        )

    def get_movements(self, limit=12):
        return self.connection.execute(
            "SELECT created_at, sku, quantity_change, reason, username FROM stock_movements ORDER BY id DESC LIMIT ?",
            (int(limit),),
        ).fetchall()

    def record_sale(self, items, method, discount_percent, username):
        if not items:
            raise ValueError("The cart is empty.")
        if method not in ("Cash", "Card"):
            raise ValueError("Choose Cash or Card.")
        if not 0 <= discount_percent <= 100:
            raise ValueError("Discount must be between 0 and 100%.")
        with self.connection:
            prepared_items = []
            for item in items:
                sku = item["sku"].strip().upper()
                quantity = int(item["quantity"])
                product = self.connection.execute(
                    "SELECT name, price, stock FROM products WHERE sku = ?", (sku,)
                ).fetchone()
                if product is None or quantity <= 0:
                    raise ValueError("A cart item is no longer available.")
                if product["stock"] < quantity:
                    raise ValueError(f"Not enough stock for {product['name']}.")
                prepared_items.append({
                    "sku": sku,
                    "name": product["name"],
                    "price": product["price"],
                    "quantity": quantity,
                })

            subtotal = round(
                sum(item["price"] * item["quantity"] for item in prepared_items), 2
            )
            discount = round(subtotal * discount_percent / 100, 2)
            tax = round((subtotal - discount) * TAX_RATE, 2)
            total = round(subtotal - discount + tax, 2)
            created_at = datetime.now().isoformat(timespec="seconds")
            cursor = self.connection.execute(
                "INSERT INTO sales(created_at, cashier, method, subtotal, discount, tax, total) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (created_at, username, method, subtotal, discount, tax, total),
            )
            sale_id = cursor.lastrowid
            for item in prepared_items:
                sku = item["sku"]
                quantity = item["quantity"]
                self.connection.execute(
                    "INSERT INTO sale_items(sale_id, sku, name, price, quantity) VALUES (?, ?, ?, ?, ?)",
                    (sale_id, sku, item["name"], item["price"], quantity),
                )
                self.connection.execute(
                    "UPDATE products SET stock = stock - ? WHERE sku = ?", (quantity, sku)
                )
                self._add_movement(sku, -quantity, "sale", username)

        return {"id": sale_id, "total": total, "change": 0.0 if method == "Card" else None}

    def get_sales(self, limit=20):
        return self.connection.execute(
            "SELECT id, created_at, cashier, method, subtotal, discount, tax, total FROM sales ORDER BY id DESC LIMIT ?",
            (int(limit),),
        ).fetchall()

    def get_today_summary(self):
        row = self.connection.execute(
            """SELECT COUNT(*) AS transactions, COALESCE(SUM(total), 0) AS sales
               FROM sales WHERE date(created_at, 'localtime') = date('now', 'localtime')"""
        ).fetchone()
        items = self.connection.execute(
            """SELECT COALESCE(SUM(si.quantity), 0) AS quantity FROM sale_items si
               JOIN sales s ON s.id = si.sale_id
               WHERE date(s.created_at, 'localtime') = date('now', 'localtime')"""
        ).fetchone()["quantity"]
        transactions = row["transactions"]
        return {
            "sales": row["sales"],
            "transactions": transactions,
            "items": items,
            "average": row["sales"] / transactions if transactions else 0,
        }

    def get_top_products(self, limit=5):
        return self.connection.execute(
            """SELECT si.name, SUM(si.quantity) AS quantity,
                      SUM(si.price * si.quantity) AS revenue
               FROM sale_items si JOIN sales s ON s.id = si.sale_id
               WHERE date(s.created_at, 'localtime') = date('now', 'localtime')
               GROUP BY si.name ORDER BY revenue DESC LIMIT ?""",
            (int(limit),),
        ).fetchall()

    def get_users(self):
        return self.connection.execute(
            "SELECT username, name, role FROM users ORDER BY username COLLATE NOCASE"
        ).fetchall()

    def add_user(self, username, name, role, password):
        if role not in ("manager", "warehouse", "cashier"):
            raise ValueError("Choose manager, warehouse, or cashier as the role.")
        with self.connection:
            self.connection.execute(
                "INSERT INTO users(username, name, role, password_hash) VALUES (?, ?, ?, ?)",
                (username.strip().lower(), name.strip(), role, _password_hash(password)),
            )

    def reset_password(self, username, password):
        with self.connection:
            cursor = self.connection.execute(
                "UPDATE users SET password_hash = ? WHERE username = ?",
                (_password_hash(password), username.strip().lower()),
            )
            if cursor.rowcount == 0:
                raise ValueError("User not found.")

    def delete_user(self, username):
        with self.connection:
            row = self.connection.execute(
                "SELECT role FROM users WHERE username = ?", (username.strip().lower(),)
            ).fetchone()
            if row is None:
                raise ValueError("User not found.")
            if row["role"] == "manager":
                count = self.connection.execute(
                    "SELECT COUNT(*) FROM users WHERE role = 'manager'"
                ).fetchone()[0]
                if count <= 1:
                    raise ValueError("Keep at least one manager account.")
            self.connection.execute("DELETE FROM users WHERE username = ?", (username.strip().lower(),))
