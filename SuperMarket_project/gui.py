"""FreshMart point-of-sale interface."""

from datetime import datetime
import sqlite3
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

import customtkinter as ctk

from database import Database


ctk.set_appearance_mode("light")
ctk.set_default_color_theme("green")

GREEN = "#176B38"
DARK = "#104B2B"
LIGHT = "#E7F5E9"
BG = "#F3F6F4"
RED = "#E54848"
GRAY = "#64716B"
MUTED = "#77847B"
TEXT = "#17251C"
TAX_RATE = 0.14
ROLES = {
    "manager": ("POS", "Warehouse", "Manager"),
    "warehouse": ("Warehouse",),
    "cashier": ("POS",),
}


def money(value):
    return f"${value:,.2f}"


def make_label(parent, text, size=13, color=TEXT, bold=False):
    return ctk.CTkLabel(
        parent,
        text=text,
        font=("Segoe UI", size, "bold" if bold else "normal"),
        text_color=color,
    )


def make_button(parent, text, command=None, color=GREEN, width=110):
    hover = {GREEN: DARK, RED: "#C23A3A", GRAY: "#4F5B55"}.get(color, DARK)
    return ctk.CTkButton(
        parent,
        text=text,
        command=command,
        width=width,
        height=38,
        fg_color=color,
        hover_color=hover,
        font=("Segoe UI", 13, "bold"),
    )


def make_table(parent, columns, widths, left_columns=(), expand=True, height=None):
    frame = ctk.CTkFrame(parent, fg_color="white", corner_radius=10)
    frame.pack(fill="both", expand=expand, pady=(8, 0))
    tree = ttk.Treeview(frame, columns=columns, show="headings", selectmode="browse")
    if height:
        tree.configure(height=height)
    for index, (column, width) in enumerate(zip(columns, widths)):
        tree.heading(column, text=column)
        tree.column(
            column,
            width=width,
            anchor="w" if index == 0 or column in left_columns else "e",
            stretch=index == 0,
        )
    scrollbar = ttk.Scrollbar(frame, command=tree.yview)
    tree.configure(yscrollcommand=scrollbar.set)
    scrollbar.pack(side="right", fill="y", padx=(0, 2), pady=2)
    tree.pack(fill="both", expand=True, padx=2, pady=2)
    tree.tag_configure("low", foreground="#D88A06")
    tree.tag_configure("out", foreground=RED)
    return tree


def fill_table(tree, rows):
    tree.delete(*tree.get_children())
    for row_id, values, tag in rows:
        tree.insert("", "end", iid=str(row_id), values=values, tags=(tag,) if tag else ())


def selected_id(tree):
    selection = tree.selection()
    return selection[0] if selection else None


def make_stat_cards(parent, names):
    row = ctk.CTkFrame(parent, fg_color="transparent")
    row.pack(fill="x", pady=(0, 10))
    values = {}
    for name in names:
        card = ctk.CTkFrame(row, fg_color="white", corner_radius=12)
        card.pack(side="left", fill="x", expand=True, padx=(0, 8))
        make_label(card, name, 12, MUTED).pack(anchor="w", padx=14, pady=(10, 0))
        values[name] = make_label(card, "-", 22, DARK, True)
        values[name].pack(anchor="w", padx=14, pady=(0, 10))
    return values


class POSPage(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color=BG)
        self.app = app
        self.cart = {}

        left = ctk.CTkFrame(self, fg_color="transparent")
        left.pack(side="left", fill="both", expand=True, padx=(18, 8), pady=16)
        right = ctk.CTkFrame(self, fg_color="white", corner_radius=14, width=310)
        right.pack(side="right", fill="y", padx=(8, 18), pady=16)
        right.pack_propagate(False)

        search_bar = ctk.CTkFrame(left, fg_color="white", corner_radius=12)
        search_bar.pack(fill="x")
        self.search = ctk.CTkEntry(
            search_bar,
            placeholder_text="Scan barcode or type SKU / name, then Enter",
            height=44,
            border_width=0,
            font=("Segoe UI", 14),
        )
        self.search.pack(side="left", fill="x", expand=True, padx=10, pady=6)
        self.search.bind("<Return>", lambda _event: self.add_from_search())
        make_button(search_bar, "Add", self.add_from_search, width=90).pack(side="right", padx=8)

        self.cart_table = make_table(
            left,
            ("Item", "SKU", "Price", "Qty", "Total"),
            (260, 90, 80, 60, 90),
            left_columns=("SKU",),
        )
        actions = ctk.CTkFrame(left, fg_color="transparent")
        actions.pack(fill="x", pady=(10, 0))
        make_button(actions, "Change qty", self.change_quantity, GRAY).pack(side="left")
        make_button(actions, "Remove", self.remove_item, RED).pack(side="left", padx=8)
        make_button(actions, "Clear", self.clear_cart, GRAY).pack(side="left")

        make_label(right, "Order summary", 20, GREEN, True).pack(
            anchor="w", padx=20, pady=(20, 12)
        )
        discount_row = ctk.CTkFrame(right, fg_color="transparent")
        discount_row.pack(fill="x", padx=20, pady=4)
        make_label(discount_row, "Discount %", 14, MUTED).pack(side="left")
        self.discount = ctk.CTkEntry(discount_row, width=70, justify="right")
        self.discount.insert(0, "0")
        self.discount.pack(side="right")
        self.discount.bind("<KeyRelease>", lambda _event: self.draw_cart())

        self.summary_values = {}
        for title in ("Subtotal", "Discount", "Tax (14%)"):
            row = ctk.CTkFrame(right, fg_color="transparent")
            row.pack(fill="x", padx=20, pady=4)
            make_label(row, title, 14, MUTED).pack(side="left")
            self.summary_values[title] = make_label(row, "$0.00", 14, TEXT, True)
            self.summary_values[title].pack(side="right")
        make_label(right, "Grand total", 14, MUTED).pack(
            anchor="w", padx=20, pady=(16, 0)
        )
        self.grand_total = make_label(right, "$0.00", 36, DARK, True)
        self.grand_total.pack(anchor="w", padx=20)
        self.payment_method = ctk.CTkSegmentedButton(right, values=["Cash", "Card"])
        self.payment_method.set("Cash")
        self.payment_method.pack(fill="x", padx=20, pady=18)
        ctk.CTkButton(
            right,
            text="PAY",
            height=60,
            font=("Segoe UI", 22, "bold"),
            command=self.pay,
        ).pack(fill="x", padx=20)

    def discount_percent(self):
        try:
            value = float(self.discount.get() or 0)
        except ValueError:
            return 0.0
        return min(100.0, max(0.0, value))

    def totals(self):
        subtotal = sum(
            float(self.app.db.get_product(sku)["price"]) * quantity
            for sku, quantity in self.cart.items()
            if self.app.db.get_product(sku) is not None
        )
        discount = round(subtotal * self.discount_percent() / 100, 2)
        tax = round((subtotal - discount) * TAX_RATE, 2)
        total = round(subtotal - discount + tax, 2)
        return round(subtotal, 2), discount, tax, total

    def draw_cart(self):
        rows = []
        for sku, quantity in self.cart.items():
            product = self.app.db.get_product(sku)
            if product is None:
                continue
            rows.append(
                (sku, (product["name"], sku, money(product["price"]), quantity,
                       money(product["price"] * quantity)), None)
            )
        fill_table(self.cart_table, rows)
        subtotal, discount, tax, total = self.totals()
        self.summary_values["Subtotal"].configure(text=money(subtotal))
        self.summary_values["Discount"].configure(text="-" + money(discount))
        self.summary_values["Tax (14%)"].configure(text=money(tax))
        self.grand_total.configure(text=money(total))

    def add_from_search(self):
        query = self.search.get().strip()
        if not query:
            return
        products = self.app.db.get_products(query)
        self.search.delete(0, "end")
        exact = [p for p in products if p["sku"].lower() == query.lower()]
        if exact:
            products = exact
        if len(products) == 0:
            messagebox.showinfo("Product", "No matching product was found.", parent=self)
            return
        if len(products) > 1:
            names = "\n".join(f"{p['sku']} — {p['name']}" for p in products[:10])
            messagebox.showinfo("Choose product", f"More than one match. Enter an exact SKU:\n\n{names}", parent=self)
            return
        self.add_product(products[0]["sku"])

    def add_product(self, sku):
        product = self.app.db.get_product(sku)
        if product is None:
            messagebox.showerror("Product", "Product not found.", parent=self)
            return
        quantity = self.cart.get(sku, 0) + 1
        if quantity > product["stock"]:
            messagebox.showwarning(
                "Stock",
                f"Only {product['stock']} of {product['name']} are in stock.",
                parent=self,
            )
            return
        self.cart[sku] = quantity
        self.draw_cart()

    def change_quantity(self):
        sku = selected_id(self.cart_table)
        if not sku:
            messagebox.showinfo("Quantity", "Select an item in the cart first.", parent=self)
            return
        product = self.app.db.get_product(sku)
        if product is None or product["stock"] < 1:
            messagebox.showwarning("Stock", "This item is currently out of stock.", parent=self)
            return
        quantity = simpledialog.askinteger(
            "Change quantity",
            f"Quantity for {product['name']} (available: {product['stock']}):",
            parent=self,
            initialvalue=self.cart[sku],
            minvalue=1,
            maxvalue=product["stock"],
        )
        if quantity is not None:
            self.cart[sku] = quantity
            self.draw_cart()

    def remove_item(self):
        sku = selected_id(self.cart_table)
        if sku:
            self.cart.pop(sku, None)
            self.draw_cart()

    def clear_cart(self):
        if not self.cart:
            return
        if messagebox.askyesno("Clear cart", "Remove all items from this cart?", parent=self):
            self.cart.clear()
            self.discount.delete(0, "end")
            self.discount.insert(0, "0")
            self.draw_cart()

    def pay(self):
        if not self.cart:
            messagebox.showinfo("Checkout", "Add an item before checkout.", parent=self)
            return
        try:
            discount_percent = float(self.discount.get() or 0)
        except ValueError:
            messagebox.showerror("Discount", "Enter a valid discount percentage.", parent=self)
            return
        if not 0 <= discount_percent <= 100:
            messagebox.showerror("Discount", "Discount must be from 0 to 100%.", parent=self)
            return

        _, _, _, total = self.totals()
        method = self.payment_method.get()
        change = 0.0
        if method == "Cash":
            received = simpledialog.askfloat(
                "Cash payment", f"Total due: {money(total)}\nAmount received:", parent=self
            )
            if received is None:
                return
            if received < total:
                messagebox.showwarning("Cash payment", "The amount received is less than the total.", parent=self)
                return
            change = round(received - total, 2)
        elif not messagebox.askyesno(
            "Card payment",
            f"Confirm demo card payment of {money(total)}?\nNo real card will be charged.",
            parent=self,
        ):
            return

        items = [
            {
                "sku": sku,
                "quantity": quantity,
                # Kept in the cart payload for compatibility with older database.py copies.
                # The current database still reads the authoritative price from SQLite.
                "price": float(self.app.db.get_product(sku)["price"]),
            }
            for sku, quantity in self.cart.items()
        ]
        try:
            sale = self.app.db.record_sale(
                items, method, discount_percent, self.app.user["username"]
            )
        except Exception as error:
            messagebox.showerror("Checkout", str(error), parent=self)
            self.app.refresh_pages()
            return

        self.cart.clear()
        self.discount.delete(0, "end")
        self.discount.insert(0, "0")
        self.draw_cart()
        self.app.refresh_pages()
        messagebox.showinfo(
            "Payment complete",
            f"Receipt #{sale['id']}\nTotal: {money(sale['total'])}\n"
            f"Payment: {method}" + (f"\nChange: {money(change)}" if method == "Cash" else ""),
            parent=self,
        )

    def refresh(self):
        self.draw_cart()


class WarehousePage(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color=BG)
        self.app = app
        box = ctk.CTkFrame(self, fg_color="transparent")
        box.pack(fill="both", expand=True, padx=18, pady=16)
        make_label(box, "Warehouse", 24, GREEN, True).pack(anchor="w", pady=(0, 8))
        self.stats = make_stat_cards(box, ("Products", "Low stock", "Out of stock", "Stock value"))
        toolbar = ctk.CTkFrame(box, fg_color="transparent")
        toolbar.pack(fill="x")
        self.filter = ctk.CTkEntry(
            toolbar, placeholder_text="Filter by name, SKU or category...", width=300, height=38
        )
        self.filter.pack(side="left")
        self.filter.bind("<KeyRelease>", lambda _event: self.refresh())
        make_button(toolbar, "Receive stock", self.receive_stock, GREEN, 130).pack(side="right", padx=(8, 0))
        make_button(toolbar, "Adjust", self.adjust_stock, GRAY, 100).pack(side="right", padx=(8, 0))
        make_button(toolbar, "Add product", self.add_product, GREEN, 130).pack(side="right", padx=(8, 0))

        self.products_table = make_table(
            box, ("SKU", "Product", "Category", "Price", "Stock", "Status"),
            (100, 260, 120, 90, 80, 110), left_columns=("Category", "Status")
        )
        make_label(box, "Latest stock movements", 14, TEXT, True).pack(anchor="w", pady=(12, 0))
        self.movements_table = make_table(
            box, ("Time", "SKU", "Change", "Reason", "By"),
            (170, 100, 80, 120, 170), left_columns=("Reason", "By"), expand=False, height=5
        )
        self.refresh()

    def refresh(self):
        products = self.app.db.get_products(self.filter.get() if hasattr(self, "filter") else "")
        rows = []
        for p in products:
            if p["stock"] <= 0:
                status, tag = "Out of stock", "out"
            elif p["stock"] <= 10:
                status, tag = "Low", "low"
            else:
                status, tag = "In stock", None
            rows.append((p["sku"], (p["sku"], p["name"], p["category"], money(p["price"]), p["stock"], status), tag))
        fill_table(self.products_table, rows)

        all_products = self.app.db.get_products()
        self.stats["Products"].configure(text=str(len(all_products)))
        self.stats["Low stock"].configure(text=str(sum(0 < p["stock"] <= 10 for p in all_products)))
        self.stats["Out of stock"].configure(text=str(sum(p["stock"] == 0 for p in all_products)))
        value = sum(p["price"] * p["stock"] for p in all_products)
        self.stats["Stock value"].configure(text=money(value))

        movements = self.app.db.get_movements(8)
        fill_table(
            self.movements_table,
            [
                (str(index), (m["created_at"].replace("T", " "), m["sku"],
                              f"{m['quantity_change']:+d}", m["reason"], m["username"]), None)
                for index, m in enumerate(movements, start=1)
            ],
        )

    def selected_sku(self):
        sku = selected_id(self.products_table)
        if not sku:
            messagebox.showinfo("Warehouse", "Select a product first.", parent=self)
        return sku

    def receive_stock(self):
        sku = self.selected_sku()
        if not sku:
            return
        quantity = simpledialog.askinteger("Receive stock", "Quantity received:", parent=self, minvalue=1)
        if quantity is not None:
            self.app.db.change_stock(sku, quantity, "received", self.app.user["username"])
            self.app.refresh_pages()

    def adjust_stock(self):
        sku = self.selected_sku()
        if not sku:
            return
        product = self.app.db.get_product(sku)
        quantity = simpledialog.askinteger(
            "Adjust stock", "Enter the counted quantity:", parent=self,
            initialvalue=product["stock"], minvalue=0
        )
        if quantity is not None:
            self.app.db.set_stock(sku, quantity, self.app.user["username"])
            self.app.refresh_pages()

    def add_product(self):
        sku = (simpledialog.askstring("Add product", "SKU / barcode:", parent=self) or "").strip().upper()
        if not sku:
            return
        name = (simpledialog.askstring("Add product", "Product name:", parent=self) or "").strip()
        if not name:
            return
        category = (simpledialog.askstring("Add product", "Category:", parent=self) or "General").strip()
        price = simpledialog.askfloat("Add product", "Price:", parent=self, minvalue=0)
        if price is None:
            return
        stock = simpledialog.askinteger("Add product", "Opening stock:", parent=self, minvalue=0)
        if stock is None:
            return
        try:
            self.app.db.add_product(
                sku, name, category, price, stock, self.app.user["username"]
            )
        except sqlite3.IntegrityError:
            messagebox.showerror("Add product", "That SKU already exists.", parent=self)
            return
        self.app.refresh_pages()


class ManagerPage(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color=BG)
        self.app = app
        box = ctk.CTkFrame(self, fg_color="transparent")
        box.pack(fill="both", expand=True, padx=18, pady=16)
        header = ctk.CTkFrame(box, fg_color="transparent")
        header.pack(fill="x", pady=(0, 8))
        make_label(header, "Manager", 24, GREEN, True).pack(side="left")
        make_button(header, "Change product price", self.change_price, GRAY, 190).pack(side="right")
        self.stats = make_stat_cards(box, ("Sales today", "Transactions", "Items sold", "Average basket"))
        columns = ctk.CTkFrame(box, fg_color="transparent")
        columns.pack(fill="both", expand=True)
        for column in (0, 1):
            columns.grid_columnconfigure(column, weight=1, uniform="columns")
        columns.grid_rowconfigure(0, weight=1)
        left = ctk.CTkFrame(columns, fg_color="transparent")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        right = ctk.CTkFrame(columns, fg_color="transparent")
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        make_label(left, "Recent sales", 14, TEXT, True).pack(anchor="w")
        self.sales_table = make_table(
            left, ("Receipt", "Time", "Cashier", "Method", "Total"),
            (80, 100, 130, 70, 90), left_columns=("Time", "Cashier", "Method")
        )
        make_label(right, "Top products today", 14, TEXT, True).pack(anchor="w")
        self.top_table = make_table(right, ("Product", "Qty", "Revenue"), (200, 60, 100), expand=False, height=5)
        users_bar = ctk.CTkFrame(right, fg_color="transparent")
        users_bar.pack(fill="x", pady=(12, 0))
        make_label(users_bar, "Users", 14, TEXT, True).pack(side="left")
        make_button(users_bar, "Delete", self.delete_user, RED, 90).pack(side="right", padx=(6, 0))
        make_button(users_bar, "Reset password", self.reset_password, GRAY, 145).pack(side="right", padx=(6, 0))
        make_button(users_bar, "Add user", self.add_user, GREEN, 105).pack(side="right", padx=(6, 0))
        self.users_table = make_table(
            right, ("Username", "Name", "Role"), (120, 180, 100), left_columns=("Name", "Role")
        )
        self.refresh()

    def refresh(self):
        summary = self.app.db.get_today_summary()
        values = (
            money(summary["sales"]), str(summary["transactions"]),
            str(summary["items"]), money(summary["average"]),
        )
        for key, value in zip(self.stats, values):
            self.stats[key].configure(text=value)

        sales = self.app.db.get_sales(12)
        fill_table(
            self.sales_table,
            [
                (str(s["id"]), (f"#{s['id']}", s["created_at"][11:16],
                                  s["cashier"], s["method"], money(s["total"])), None)
                for s in sales
            ],
        )
        top = self.app.db.get_top_products(5)
        fill_table(
            self.top_table,
            [(str(index), (p["name"], p["quantity"], money(p["revenue"])), None)
             for index, p in enumerate(top, start=1)],
        )
        users = self.app.db.get_users()
        fill_table(
            self.users_table,
            [(u["username"], (u["username"], u["name"], u["role"]), None) for u in users],
        )

    def change_price(self):
        sku = (simpledialog.askstring("Change price", "Product SKU:", parent=self) or "").strip().upper()
        if not sku:
            return
        product = self.app.db.get_product(sku)
        if product is None:
            messagebox.showerror("Change price", "Product not found.", parent=self)
            return
        price = simpledialog.askfloat(
            "Change price", f"New price for {product['name']}:", parent=self, minvalue=0
        )
        if price is not None:
            self.app.db.set_price(sku, price)
            self.app.refresh_pages()

    def add_user(self):
        username = (simpledialog.askstring("Add user", "Username:", parent=self) or "").strip().lower()
        if not username:
            return
        name = (simpledialog.askstring("Add user", "Full name:", parent=self) or "").strip()
        if not name:
            return
        role = (simpledialog.askstring(
            "Add user", "Role (manager / warehouse / cashier):", parent=self
        ) or "").strip().lower()
        if role not in ROLES:
            messagebox.showerror("Add user", "Role must be manager, warehouse, or cashier.", parent=self)
            return
        password = simpledialog.askstring("Add user", "Password (at least 4 characters):", parent=self, show="*") or ""
        if len(password) < 4:
            messagebox.showerror("Add user", "Password must have at least 4 characters.", parent=self)
            return
        try:
            self.app.db.add_user(username, name, role, password)
        except sqlite3.IntegrityError:
            messagebox.showerror("Add user", "That username already exists.", parent=self)
            return
        self.app.refresh_pages()

    def selected_username(self):
        username = selected_id(self.users_table)
        if not username:
            messagebox.showinfo("Users", "Select a user first.", parent=self)
        return username

    def delete_user(self):
        username = self.selected_username()
        if not username:
            return
        if username == self.app.user["username"]:
            messagebox.showerror("Delete user", "You cannot delete the account you are using.", parent=self)
            return
        if not messagebox.askyesno("Delete user", f"Delete '{username}'?", parent=self):
            return
        try:
            self.app.db.delete_user(username)
        except ValueError as error:
            messagebox.showerror("Delete user", str(error), parent=self)
            return
        self.app.refresh_pages()

    def reset_password(self):
        username = self.selected_username()
        if not username:
            return
        password = simpledialog.askstring(
            "Reset password", f"New password for {username}:", parent=self, show="*"
        ) or ""
        if len(password) < 4:
            messagebox.showerror("Reset password", "Password must have at least 4 characters.", parent=self)
            return
        self.app.db.reset_password(username, password)
        messagebox.showinfo("Reset password", "Password updated.", parent=self)


class FreshMartApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.db = Database()
        self.user = None
        self._clock_after = None
        self.title("FreshMart POS")
        self.geometry("1280x760")
        self.minsize(1100, 680)
        self.configure(fg_color=BG)
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(
            "Treeview", rowheight=28, font=("Segoe UI", 11),
            background="white", fieldbackground="white"
        )
        style.configure(
            "Treeview.Heading", font=("Segoe UI", 11, "bold"),
            background=LIGHT, foreground=GREEN
        )
        style.map(
            "Treeview", background=[("selected", LIGHT)],
            foreground=[("selected", DARK)]
        )
        self.protocol("WM_DELETE_WINDOW", self.close_app)
        self.show_login()

    def clear_window(self):
        if self._clock_after is not None:
            try:
                self.after_cancel(self._clock_after)
            except tk.TclError:
                pass
            self._clock_after = None
        for widget in self.winfo_children():
            widget.destroy()

    def show_login(self):
        self.clear_window()
        self.user = None
        card = ctk.CTkFrame(self, fg_color="white", corner_radius=14, width=390, height=450)
        card.place(relx=0.5, rely=0.5, anchor="center")
        card.pack_propagate(False)
        make_label(card, "FreshMart POS", 26, GREEN, True).pack(pady=(34, 2))
        make_label(card, "Sign in to continue", 13, MUTED).pack(pady=(0, 22))
        self.username_entry = ctk.CTkEntry(card, placeholder_text="Username", height=42, width=300)
        self.username_entry.pack(pady=6)
        self.username_entry.insert(0, "manager")
        self.password_entry = ctk.CTkEntry(card, placeholder_text="Password", show="*", height=42, width=300)
        self.password_entry.pack(pady=6)
        self.password_entry.insert(0, "1234")
        self.login_error = make_label(card, "", 12, RED)
        self.login_error.pack(pady=4)
        ctk.CTkButton(
            card, text="Login", height=44, width=300,
            font=("Segoe UI", 14, "bold"), command=self.login
        ).pack(pady=8)
        make_label(
            card,
            "Demo users: manager / store / cashier\nPassword: 1234",
            11,
            MUTED,
        ).pack(pady=(10, 0))
        self.username_entry.bind("<Return>", lambda _event: self.password_entry.focus_set())
        self.password_entry.bind("<Return>", lambda _event: self.login())
        self.after(100, self.username_entry.focus_set)

    def login(self):
        user = self.db.authenticate(self.username_entry.get(), self.password_entry.get())
        if user is None:
            self.login_error.configure(text="Wrong username or password")
            self.password_entry.delete(0, "end")
            return
        self.user = dict(user)
        self.show_main()

    def show_main(self):
        # The authenticated user is saved before the login widgets are removed.
        if self.user is None:
            return
        self.clear_window()
        top = ctk.CTkFrame(self, height=60, fg_color=DARK, corner_radius=0)
        top.pack(fill="x")
        top.pack_propagate(False)
        make_label(top, "FreshMart POS", 22, "white", True).pack(side="left", padx=24)
        make_button(top, "Logout", self.show_login, RED, 90).pack(side="right", padx=20)
        make_label(top, f"{self.user['name']} ({self.user['role']})", 13, "white").pack(side="right", padx=10)
        self.clock_label = make_label(top, "", 13, "#D7EBDD")
        self.clock_label.pack(side="right", padx=20)
        sidebar = ctk.CTkFrame(self, width=170, fg_color=DARK, corner_radius=0)
        sidebar.pack(fill="y", side="left")
        sidebar.pack_propagate(False)
        content = ctk.CTkFrame(self, fg_color=BG, corner_radius=0)
        content.pack(fill="both", expand=True, side="left")

        page_types = {"POS": POSPage, "Warehouse": WarehousePage, "Manager": ManagerPage}
        self.pages = {}
        self.nav_buttons = {}
        for name in ROLES[self.user["role"]]:
            page = page_types[name](content, self)
            page.place(relx=0, rely=0, relwidth=1, relheight=1)
            self.pages[name] = page
            button = ctk.CTkButton(
                sidebar,
                text=name,
                height=48,
                anchor="w",
                fg_color="transparent",
                hover_color="#267747",
                font=("Segoe UI", 14),
                command=lambda selected=name: self.go_to_page(selected),
            )
            button.pack(fill="x", padx=10, pady=4)
            self.nav_buttons[name] = button
        self.go_to_page(next(iter(self.pages)))
        self.update_clock()

    def go_to_page(self, name):
        for page_name, button in self.nav_buttons.items():
            button.configure(fg_color="#238448" if page_name == name else "transparent")
        page = self.pages[name]
        page.tkraise()
        page.refresh()

    def refresh_pages(self):
        for page in getattr(self, "pages", {}).values():
            page.refresh()

    def update_clock(self):
        if self.winfo_exists() and getattr(self, "clock_label", None) is not None:
            if self.clock_label.winfo_exists():
                self.clock_label.configure(text=datetime.now().strftime("%d %b %Y   %H:%M:%S"))
                self._clock_after = self.after(1000, self.update_clock)

    def close_app(self):
        if self._clock_after is not None:
            try:
                self.after_cancel(self._clock_after)
            except tk.TclError:
                pass
        self.db.close()
        self.destroy()
