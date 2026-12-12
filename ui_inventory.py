"""Warehouse screen: product list and stock movement controls."""

import customtkinter as ctk
from datetime import date, timedelta
from tkinter import messagebox, simpledialog

from exceptions import AppError
from utils import BG, GRAY, GREEN, TEXT, button, fill, label, money, selected, stat_cards, table


class WarehousePage(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color=BG)
        self.app = app
        box = ctk.CTkFrame(self, fg_color="transparent")
        box.pack(fill="both", expand=True, padx=18, pady=16)
        label(box, "Warehouse", 24, GREEN, True).pack(anchor="w", pady=(0, 8))
        self.stats = stat_cards(box, ("Products", "Low stock", "Out of stock", "Stock value"))
        bar = ctk.CTkFrame(box, fg_color="transparent")
        bar.pack(fill="x")
        self.search = ctk.CTkEntry(bar, placeholder_text="Filter by name, SKU or category...", width=300)
        self.search.pack(side="left")
        self.search.bind("<KeyRelease>", lambda _e: self.refresh())
        button(bar, "Receive stock", self.receive, GREEN, 130).pack(side="right", padx=(8, 0))
        button(bar, "Adjust", self.adjust, GRAY, 100).pack(side="right", padx=(8, 0))
        button(bar, "Set expiry", self.set_expiry, GRAY, 110).pack(side="right", padx=(8, 0))
        button(bar, "Add product", self.add, GREEN, 130).pack(side="right", padx=(8, 0))
        self.products = table(box, ("SKU", "Product", "Category", "Price", "Stock", "Expiry", "Status"),
                                (90, 220, 100, 80, 65, 105, 110), left=("Category", "Expiry", "Status"))
        label(box, "Latest stock movements", 14, TEXT, True).pack(anchor="w", pady=(12, 0))
        self.movements = table(box, ("Time", "SKU", "Change", "Reason", "By"),
                                (160, 100, 80, 120, 160), left=("Reason", "By"), expand=False, height=5)
        self.refresh()

    def refresh(self):
        products = self.app.service.get_products(self.search.get() if hasattr(self, "search") else "")
        rows = []
        for p in products:
            expiry = date.fromisoformat(p.expiry_date) if p.expiry_date else None
            if p.stock == 0:
                status, tag = "Out of stock", "out"
            elif expiry and expiry < date.today():
                status, tag = "Expired", "expired"
            elif expiry and expiry <= date.today() + timedelta(days=30):
                status, tag = "Expiring soon", "soon"
            elif p.stock <= 10:
                status, tag = "Low", "low"
            else:
                status, tag = "In stock", None
            rows.append((p.sku, (p.sku, p.name, p.category, money(p.price), p.stock,
                                    p.expiry_date or "Not set", status), tag))
        fill(self.products, rows)
        all_products = self.app.service.get_products()
        values = (len(all_products), sum(0 < p.stock <= 10 for p in all_products),
                    sum(p.stock == 0 for p in all_products),
                  money(sum(p.price * p.stock for p in all_products)))
        for key, value in zip(self.stats, values):
            self.stats[key].configure(text=str(value))
        fill(self.movements, [
            (str(i), (m["created_at"][11:19], m["sku"], f"{m['quantity_change']:+d}",
                        m["reason"], m["username"]), None)
            for i, m in enumerate(self.app.service.get_movements(8), 1)
        ])

    def selected_product(self):
        sku = selected(self.products)
        if not sku:
            messagebox.showinfo("Warehouse", "Select a product first.", parent=self)
        return sku

    def receive(self):
        sku = self.selected_product()
        if sku:
            amount = simpledialog.askinteger("Receive stock", "Quantity received:", parent=self, minvalue=1)
            if amount is not None:
                self._change(sku, amount, "received")

    def adjust(self):
        sku = self.selected_product()
        if sku:
            product = self.app.service.get_product(sku)
            amount = simpledialog.askinteger("Adjust stock", "Counted quantity:", parent=self,
                                                initialvalue=product.stock, minvalue=0)
            if amount is not None:
                try:
                    self.app.service.set_stock(sku, amount, self.app.user.username)
                    self.app.refresh_pages()
                except AppError as error:
                    messagebox.showerror("Stock", str(error), parent=self)

    def set_expiry(self):
        sku = self.selected_product()
        if not sku:
            return
        product = self.app.service.get_product(sku)
        value = simpledialog.askstring("Expiry date", "Date in YYYY-MM-DD format (blank clears it):",
                                        parent=self, initialvalue=product.expiry_date or "")
        if value is not None:
            try:
                self.app.service.set_expiry_date(sku, value)
                self.app.refresh_pages()
            except AppError as error:
                messagebox.showerror("Expiry date", str(error), parent=self)

    def add(self):
        sku = (simpledialog.askstring("Add product", "SKU / barcode:", parent=self) or "").strip()
        name = (simpledialog.askstring("Add product", "Product name:", parent=self) or "").strip()
        if not sku or not name:
            return
        category = (simpledialog.askstring("Add product", "Category:", parent=self) or "General").strip()
        price = simpledialog.askfloat("Add product", "Price:", parent=self, minvalue=0)
        stock = simpledialog.askinteger("Add product", "Opening stock:", parent=self, minvalue=0)
        expiry = simpledialog.askstring("Add product", "Expiry date (YYYY-MM-DD):", parent=self)
        if price is None or stock is None or not expiry:
            return
        try:
            self.app.service.add_product(sku, name, category, price, stock,
                                    self.app.user.username, expiry)
            self.app.refresh_pages()
        except AppError as error:
            messagebox.showerror("Add product", str(error), parent=self)

    def _change(self, sku, amount, reason):
        try:
            self.app.service.change_stock(sku, amount, reason, self.app.user.username)
            self.app.refresh_pages()
        except AppError as error:
            messagebox.showerror("Stock", str(error), parent=self)
