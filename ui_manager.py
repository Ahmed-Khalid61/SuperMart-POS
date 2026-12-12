"""Manager dashboard, user controls, and CSV export."""

import customtkinter as ctk
from tkinter import messagebox, simpledialog

from analytics import Analytics
from exceptions import AppError
from utils import BG, GRAY, GREEN, RED, TEXT, button, fill, label, money, selected, stat_cards, table


class ManagerPage(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color=BG)
        self.app, self.analytics = app, Analytics(app.service)
        box = ctk.CTkFrame(self, fg_color="transparent")
        box.pack(fill="both", expand=True, padx=18, pady=16)
        header = ctk.CTkFrame(box, fg_color="transparent")
        header.pack(fill="x", pady=(0, 8))
        label(header, "Manager", 24, GREEN, True).pack(side="left")
        button(header, "Export sales CSV", self.export_csv, GRAY, 155).pack(side="right")
        button(header, "Change price", self.change_price, GREEN, 130).pack(side="right", padx=8)
        self.stats = stat_cards(box, ("Sales today", "Transactions", "Items sold", "Average basket"))

        columns = ctk.CTkFrame(box, fg_color="transparent")
        columns.pack(fill="both", expand=True)
        for i in (0, 1):
            columns.grid_columnconfigure(i, weight=1, uniform="manager")
        columns.grid_rowconfigure(0, weight=1)
        left = ctk.CTkFrame(columns, fg_color="transparent")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        right = ctk.CTkFrame(columns, fg_color="transparent")
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        label(left, "Recent sales", 14, TEXT, True).pack(anchor="w")
        self.sales = table(left, ("Receipt", "Time", "Cashier", "Method", "Total"),
                           (80, 75, 130, 70, 90), left=("Time", "Cashier", "Method"))
        label(right, "Top products today", 14, TEXT, True).pack(anchor="w")
        self.top = table(right, ("Product", "Qty", "Revenue"), (200, 60, 100), expand=False, height=5)
        bar = ctk.CTkFrame(right, fg_color="transparent")
        bar.pack(fill="x", pady=(12, 0))
        label(bar, "Users", 14, TEXT, True).pack(side="left")
        button(bar, "Delete", self.delete_user, RED, 85).pack(side="right", padx=(5, 0))
        button(bar, "Reset password", self.reset_password, GRAY, 140).pack(side="right", padx=(5, 0))
        button(bar, "Add user", self.add_user, GREEN, 100).pack(side="right", padx=(5, 0))
        self.users = table(right, ("Username", "Name", "Role"), (120, 180, 100), left=("Name", "Role"))
        self.refresh()

    def refresh(self):
        summary = self.analytics.daily_summary()
        values = (money(summary.sales), summary.transactions, summary.items, money(summary.average))
        for key, value in zip(self.stats, values):
            self.stats[key].configure(text=str(value))
        fill(self.sales, [(s.id, (f"#{s.id}", s.created_at[11:16], s.cashier,
                                 s.method, money(s.total)), None)
                          for s in self.app.service.get_sales(12)])
        fill(self.top, [(i, (name, qty, money(revenue)), None)
                        for i, (name, qty, revenue) in enumerate(self.analytics.top_products(), 1)])
        fill(self.users, [(u.username, (u.username, u.name, u.role), None)
                          for u in self.app.service.get_users()])

    def export_csv(self):
        try:
            path = self.analytics.export_sales_csv()
            messagebox.showinfo("Report", f"CSV report saved to:\n{path}", parent=self)
        except OSError as error:
            messagebox.showerror("Report", str(error), parent=self)

    def change_price(self):
        sku = (simpledialog.askstring("Change price", "Product SKU:", parent=self) or "").strip().upper()
        product = self.app.service.get_product(sku) if sku else None
        if not product:
            if sku:
                messagebox.showerror("Price", "Product not found.", parent=self)
            return
        price = simpledialog.askfloat("Change price", f"New price for {product.name}:",
                                        parent=self, minvalue=0)
        if price is not None:
            try:
                self.app.service.set_price(sku, price)
                self.app.refresh_pages()
            except AppError as error:
                messagebox.showerror("Price", str(error), parent=self)

    def add_user(self):
        username = (simpledialog.askstring("Add user", "Username:", parent=self) or "").strip().lower()
        name = (simpledialog.askstring("Add user", "Full name:", parent=self) or "").strip()
        role = (simpledialog.askstring("Add user", "Role: manager / warehouse / cashier", parent=self) or "").strip().lower()
        password = simpledialog.askstring("Add user", "Password (4+ characters):", parent=self, show="*") or ""
        try:
            self.app.service.add_user(username, name, role, password)
            self.app.refresh_pages()
        except AppError as error:
            messagebox.showerror("Add user", str(error), parent=self)

    def selected_user(self):
        username = selected(self.users)
        if not username:
            messagebox.showinfo("Users", "Select a user first.", parent=self)
        return username

    def delete_user(self):
        username = self.selected_user()
        if not username:
            return
        if username == self.app.user.username:
            messagebox.showerror("Users", "You cannot delete your current account.", parent=self)
            return
        if messagebox.askyesno("Delete user", f"Delete {username}?", parent=self):
            try:
                self.app.service.delete_user(username)
                self.app.refresh_pages()
            except AppError as error:
                messagebox.showerror("Users", str(error), parent=self)

    def reset_password(self):
        username = self.selected_user()
        if not username:
            return
        password = simpledialog.askstring("Reset password", f"New password for {username}:",
                                            parent=self, show="*") or ""
        try:
            self.app.service.reset_password(username, password)
            messagebox.showinfo("Password", "Password updated.", parent=self)
        except AppError as error:
            messagebox.showerror("Password", str(error), parent=self)
