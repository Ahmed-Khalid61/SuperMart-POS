"""SQLite storage only: schema, queries, and transactions."""

import sqlite3
from pathlib import Path

from data import PRODUCTS


DB_PATH = Path(__file__).with_name("supermarket.db")


class Database:
    def __init__(self, path=DB_PATH):
        self.path = Path(path)
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys=ON")
        self._schema()
        self._seed_products()
        (self.path.parent / "receipts").mkdir(exist_ok=True)
        (self.path.parent / "reports").mkdir(exist_ok=True)

    def _schema(self):
        self.connection.executescript("""
            CREATE TABLE IF NOT EXISTS products(
                sku TEXT PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL,
                price REAL NOT NULL CHECK(price>=0), stock INTEGER NOT NULL CHECK(stock>=0), expiry_date TEXT);
            CREATE TABLE IF NOT EXISTS users(
                username TEXT PRIMARY KEY, name TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('manager','warehouse','cashier')), password_hash TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS sales(
                id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, cashier TEXT NOT NULL,
                method TEXT NOT NULL CHECK(method IN ('Cash','Card')), subtotal REAL NOT NULL,
                discount REAL NOT NULL, tax REAL NOT NULL, total REAL NOT NULL,
                cash_received REAL, change_amount REAL NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS sale_items(
                id INTEGER PRIMARY KEY AUTOINCREMENT, sale_id INTEGER NOT NULL REFERENCES sales(id) ON DELETE CASCADE,
                sku TEXT NOT NULL, name TEXT NOT NULL, price REAL NOT NULL, quantity INTEGER NOT NULL CHECK(quantity>0));
            CREATE TABLE IF NOT EXISTS stock_movements(
                id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, sku TEXT NOT NULL,
                quantity_change INTEGER NOT NULL, reason TEXT NOT NULL, username TEXT NOT NULL);
        """)
        self._migrate()
        self.connection.commit()

    def _migrate(self):
        columns = lambda table: {row[1] for row in self.connection.execute(f"PRAGMA table_info({table})")}
        if "expiry_date" not in columns("products"):
            self.connection.execute("ALTER TABLE products ADD COLUMN expiry_date TEXT")
        sales = columns("sales")
        if "cash_received" not in sales:
            self.connection.execute("ALTER TABLE sales ADD COLUMN cash_received REAL")
        if "change_amount" not in sales:
            self.connection.execute("ALTER TABLE sales ADD COLUMN change_amount REAL NOT NULL DEFAULT 0")

    def _seed_products(self):
        with self.connection:
            if not self.connection.execute("SELECT 1 FROM products LIMIT 1").fetchone():
                self.connection.executemany(
                    "INSERT INTO products(sku,name,category,price,stock,expiry_date) VALUES(?,?,?,?,?,?)",
                    PRODUCTS,
                )

    def close(self):
        self.connection.close()

    def select_products(self, search=""):
        term = f"%{search}%"
        return self.connection.execute(
            "SELECT sku,name,category,price,stock,expiry_date FROM products "
            "WHERE ?='' OR sku LIKE ? OR name LIKE ? OR category LIKE ? ORDER BY name COLLATE NOCASE",
            (search, term, term, term),
        ).fetchall()

    def select_product(self, sku):
        return self.connection.execute(
            "SELECT sku,name,category,price,stock,expiry_date FROM products WHERE sku=?", (sku,)
        ).fetchone()

    def insert_product(self, sku, name, category, price, stock, expiry_date, username, created_at):
        with self.connection:
            self.connection.execute(
                "INSERT INTO products(sku,name,category,price,stock,expiry_date) VALUES(?,?,?,?,?,?)",
                (sku, name, category, price, stock, expiry_date),
            )
            if stock:
                self._insert_movement(created_at, sku, stock, "opening stock", username)

    def update_stock(self, sku, change, reason, username, created_at):
        with self.connection:
            changed = self.connection.execute(
                "UPDATE products SET stock=stock+? WHERE sku=?", (change, sku)
            ).rowcount
            if changed:
                self._insert_movement(created_at, sku, change, reason, username)
            return changed

    def update_price(self, sku, price):
        with self.connection:
            return self.connection.execute("UPDATE products SET price=? WHERE sku=?", (price, sku)).rowcount

    def update_expiry(self, sku, value):
        with self.connection:
            return self.connection.execute("UPDATE products SET expiry_date=? WHERE sku=?", (value, sku)).rowcount

    def _insert_movement(self, created_at, sku, change, reason, username):
        self.connection.execute(
            "INSERT INTO stock_movements(created_at,sku,quantity_change,reason,username) VALUES(?,?,?,?,?)",
            (created_at, sku, change, reason, username),
        )

    def select_movements(self, limit=12):
        return self.connection.execute(
            "SELECT * FROM stock_movements ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()

    def insert_sale(self, created_at, cashier, method, subtotal, discount, tax, total,
                    cash_received, change, items):
        with self.connection:
            cursor = self.connection.execute(
                "INSERT INTO sales(created_at,cashier,method,subtotal,discount,tax,total,cash_received,change_amount) "
                "VALUES(?,?,?,?,?,?,?,?,?)",
                (created_at, cashier, method, subtotal, discount, tax, total, cash_received, change),
            )
            sale_id = cursor.lastrowid
            for sku, name, price, quantity in items:
                self.connection.execute(
                    "INSERT INTO sale_items(sale_id,sku,name,price,quantity) VALUES(?,?,?,?,?)",
                    (sale_id, sku, name, price, quantity),
                )
                changed = self.connection.execute(
                    "UPDATE products SET stock=stock-? WHERE sku=? AND stock>=?",
                    (quantity, sku, quantity),
                ).rowcount
                if not changed:
                    raise sqlite3.IntegrityError("Product stock changed while checkout was in progress.")
                self._insert_movement(created_at, sku, -quantity, "sale", cashier)
        return sale_id

    def select_sales(self, limit=1000):
        return self.connection.execute("SELECT * FROM sales ORDER BY id DESC LIMIT ?", (limit,)).fetchall()

    def select_sale_items(self):
        return self.connection.execute(
            "SELECT sale_id,sku,name,price,quantity FROM sale_items ORDER BY id"
        ).fetchall()

    def select_users(self):
        return self.connection.execute("SELECT * FROM users ORDER BY username").fetchall()

    def select_user(self, username):
        return self.connection.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()

    def insert_user(self, username, name, role, password_hash):
        with self.connection:
            self.connection.execute(
                "INSERT INTO users(username,name,role,password_hash) VALUES(?,?,?,?)",
                (username, name, role, password_hash),
            )

    def update_password(self, username, password_hash):
        with self.connection:
            return self.connection.execute(
                "UPDATE users SET password_hash=? WHERE username=?", (password_hash, username)
            ).rowcount

    def delete_user(self, username):
        with self.connection:
            return self.connection.execute("DELETE FROM users WHERE username=?", (username,)).rowcount
