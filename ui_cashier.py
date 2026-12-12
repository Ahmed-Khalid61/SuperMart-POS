"""Cashier screen: product lookup, cart, invoice totals, and checkout."""

import customtkinter as ctk
from pathlib import Path
from tkinter import messagebox, simpledialog
import webbrowser

from analytics import calculate_invoice
from exceptions import AppError
from models import Cart
from utils import BG, DARK, GRAY, GREEN, MUTED, RED, TEXT, button, fill, label, money, selected, table


class POSPage(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color=BG)
        self.app, self.cart = app, Cart()
        left = ctk.CTkFrame(self, fg_color="transparent")
        left.pack(side="left", fill="both", expand=True, padx=(18, 8), pady=16)
        right = ctk.CTkFrame(self, fg_color="white", corner_radius=14, width=310)
        right.pack(side="right", fill="y", padx=(8, 18), pady=16)
        right.pack_propagate(False)

        bar = ctk.CTkFrame(left, fg_color="white", corner_radius=12)
        bar.pack(fill="x")
        self.search = ctk.CTkEntry(bar, placeholder_text="Scan barcode or type SKU / name",
                                   height=44, border_width=0, font=("Segoe UI", 14))
        self.search.pack(side="left", fill="x", expand=True, padx=10, pady=6)
        self.search.bind("<Return>", lambda _e: self.add_from_search())
        button(bar, "Add", self.add_from_search, width=90).pack(side="right", padx=8)
        self.cart_table = table(left, ("Item", "SKU", "Price", "Qty", "Total"),
                                (260, 90, 80, 60, 90), left=("SKU",))
        actions = ctk.CTkFrame(left, fg_color="transparent")
        actions.pack(fill="x", pady=(10, 0))
        button(actions, "Change qty", self.change_quantity, GRAY).pack(side="left")
        button(actions, "Remove", self.remove_item, RED).pack(side="left", padx=8)
        button(actions, "Clear", self.clear_cart, GRAY).pack(side="left")

        label(right, "Order summary", 20, GREEN, True).pack(anchor="w", padx=20, pady=(20, 12))
        discount_row = ctk.CTkFrame(right, fg_color="transparent")
        discount_row.pack(fill="x", padx=20, pady=4)
        label(discount_row, "Discount %", 14, MUTED).pack(side="left")
        self.discount = ctk.CTkEntry(discount_row, width=70, justify="right")
        self.discount.insert(0, "0")
        self.discount.pack(side="right")
        self.discount.bind("<KeyRelease>", lambda _e: self.draw_cart())
        self.totals_labels = {}
        for title in ("Subtotal", "Discount", "Tax (14%)"):
            row = ctk.CTkFrame(right, fg_color="transparent")
            row.pack(fill="x", padx=20, pady=4)
            label(row, title, 14, MUTED).pack(side="left")
            self.totals_labels[title] = label(row, "$0.00", 14, TEXT, True)
            self.totals_labels[title].pack(side="right")
        label(right, "Grand total", 14, MUTED).pack(anchor="w", padx=20, pady=(16, 0))
        self.total_label = label(right, "$0.00", 36, DARK, True)
        self.total_label.pack(anchor="w", padx=20)
        self.method = ctk.CTkSegmentedButton(right, values=["Cash", "Card"])
        self.method.set("Cash")
        self.method.pack(fill="x", padx=20, pady=18)
        ctk.CTkButton(right, text="PAY", height=60, font=("Segoe UI", 22, "bold"),
                      command=self.pay).pack(fill="x", padx=20)

    def invoice(self):
        try:
            discount = float(self.discount.get() or 0)
        except ValueError as error:
            raise AppError("Enter a valid discount percentage.") from error
        lines = []
        for item in self.cart.items():
            product = self.app.db.get_product(item.sku)
            if product:
                lines.append(type(item)(item.sku, item.quantity, product.name, product.price))
        return calculate_invoice(lines, discount)

    def draw_cart(self):
        rows = []
        for item in self.cart.items():
            product = self.app.db.get_product(item.sku)
            if product:
                rows.append((item.sku, (product.name, item.sku, money(product.price),
                                         item.quantity, money(product.price * item.quantity)), None))
        fill(self.cart_table, rows)
        try:
            invoice = self.invoice()
            values = (money(invoice.subtotal), "-" + money(invoice.discount), money(invoice.tax))
            for key, value in zip(self.totals_labels, values):
                self.totals_labels[key].configure(text=value)
            self.total_label.configure(text=money(invoice.total))
        except AppError:
            pass

    def add_from_search(self):
        query = self.search.get().strip()
        if not query:
            return
        products = self.app.db.get_products(query)
        self.search.delete(0, "end")
        exact = [p for p in products if p.sku.lower() == query.lower()]
        if exact:
            products = exact
        if not products:
            messagebox.showinfo("Product", "No matching product was found.", parent=self)
            return
        if len(products) > 1:
            choices = "\n".join(f"{p.sku} — {p.name}" for p in products[:8])
            message = f"More than one match; enter an exact SKU:\n\n{choices}"
            messagebox.showinfo("Product", message, parent=self)
            return
        self.add_product(products[0])

    def add_product(self, product):
        try:
            self.cart.add(product)
            self.draw_cart()
        except AppError as error:
            messagebox.showwarning("Stock", str(error), parent=self)

    def change_quantity(self):
        sku = selected(self.cart_table)
        if not sku:
            messagebox.showinfo("Cart", "Select an item first.", parent=self)
            return
        product = self.app.db.get_product(sku)
        quantity = simpledialog.askinteger("Quantity", f"Quantity for {product.name}:", parent=self,
                                           initialvalue=self.cart.quantities[sku], minvalue=1,
                                           maxvalue=max(1, product.stock))
        if quantity is not None:
            try:
                self.cart.set_quantity(product, quantity)
                self.draw_cart()
            except AppError as error:
                messagebox.showwarning("Stock", str(error), parent=self)

    def remove_item(self):
        sku = selected(self.cart_table)
        if sku:
            self.cart.remove(sku)
            self.draw_cart()

    def clear_cart(self):
        if self.cart and messagebox.askyesno("Clear cart", "Remove all cart items?", parent=self):
            self.cart.clear()
            self.discount.delete(0, "end")
            self.discount.insert(0, "0")
            self.draw_cart()

    def pay(self):
        if not self.cart:
            messagebox.showinfo("Checkout", "Add an item before checkout.", parent=self)
            return
        try:
            invoice = self.invoice()
            if not 0 <= float(self.discount.get() or 0) <= 100:
                raise AppError("Discount must be between 0 and 100%.")
        except AppError as error:
            messagebox.showerror("Checkout", str(error), parent=self)
            return
        method, received = self.method.get(), None
        if method == "Cash":
            received = simpledialog.askfloat("Cash payment", f"Total: {money(invoice.total)}\nReceived:", parent=self)
            if received is None:
                return
            if received < invoice.total:
                messagebox.showwarning("Cash", "Received amount is less than the total.", parent=self)
                return
        elif not messagebox.askyesno("Card", f"Confirm demo payment of {money(invoice.total)}?", parent=self):
            return
        try:
            invoice = self.app.db.record_sale(self.cart.items(), method, float(self.discount.get() or 0),
                                               self.app.user.username, cash_received=received)
        except AppError as error:
            messagebox.showerror("Checkout", str(error), parent=self)
            self.app.refresh_pages()
            return
        self.cart.clear()
        self.discount.delete(0, "end")
        self.discount.insert(0, "0")
        self.draw_cart()
        self.app.refresh_pages()
        self.show_invoice(invoice)

    def show_invoice(self, invoice):
        window = ctk.CTkToplevel(self)
        window.title(f"Receipt #{invoice.id}")
        window.geometry("500x650")
        window.resizable(False, False)
        window.configure(fg_color=BG)
        window.transient(self.winfo_toplevel())
        window.grab_set()

        header = ctk.CTkFrame(window, fg_color=DARK, corner_radius=0, height=100)
        header.pack(fill="x")
        header.pack_propagate(False)
        label(header, "FRESHMART", 24, "white", True).pack(pady=(18, 2))
        label(header, "PAYMENT RECEIPT", 12, "#D7EBDD", True).pack()

        meta = ctk.CTkFrame(window, fg_color="white", corner_radius=12)
        meta.pack(fill="x", padx=22, pady=(16, 10))
        label(meta, f"Receipt #{invoice.id}", 15, GREEN, True).pack(anchor="w", padx=16, pady=(12, 2))
        label(meta, f"{invoice.created_at.replace('T', '  ')}  ·  {invoice.cashier}", 12, MUTED).pack(
            anchor="w", padx=16, pady=(0, 12))

        body = ctk.CTkScrollableFrame(window, fg_color="white", corner_radius=12)
        body.pack(fill="both", expand=True, padx=22, pady=8)
        for item in invoice.items:
            row = ctk.CTkFrame(body, fg_color="transparent")
            row.pack(fill="x", pady=5)
            label(row, f"{item.name}  × {item.quantity}", 13, TEXT, True).pack(side="left")
            label(row, money(item.total), 13, DARK, True).pack(side="right")
            label(body, f"{money(item.price)} each", 11, MUTED).pack(anchor="w", padx=2)

        totals = ctk.CTkFrame(window, fg_color="white", corner_radius=12)
        totals.pack(fill="x", padx=22, pady=8)
        for title, value in (("Subtotal", money(invoice.subtotal)),
                             ("Discount", "-" + money(invoice.discount)),
                             ("Tax (14%)", money(invoice.tax))):
            row = ctk.CTkFrame(totals, fg_color="transparent")
            row.pack(fill="x", padx=16, pady=3)
            label(row, title, 12, MUTED).pack(side="left")
            label(row, value, 12, TEXT, True).pack(side="right")
        row = ctk.CTkFrame(totals, fg_color=GREEN, corner_radius=8)
        row.pack(fill="x", padx=12, pady=(8, 12))
        label(row, "TOTAL PAID", 14, "white", True).pack(side="left", padx=12, pady=10)
        label(row, money(invoice.total), 20, "white", True).pack(side="right", padx=12, pady=6)
        method = f"Payment: {invoice.method}"
        if invoice.cash_received is not None:
            method += f"   ·   Received {money(invoice.cash_received)}   ·   Change {money(invoice.change)}"
        label(window, method, 11, MUTED).pack(pady=(0, 2))
        if invoice.receipt_pdf:
            label(window, "Print-ready PDF saved in receipts/.", 11, MUTED).pack(pady=(0, 8))
        else:
            label(window, f"PDF unavailable: {invoice.receipt_error or 'check receipts/'}", 10, RED).pack(pady=(0, 8))
        actions = ctk.CTkFrame(window, fg_color="transparent")
        actions.pack(pady=(0, 16))
        button(actions, "Done", window.destroy, GRAY, 120).pack(side="left", padx=6)
        button(actions, "Open PDF / Print", lambda: self.open_pdf(invoice), GREEN, 170).pack(side="left", padx=6)

    @staticmethod
    def open_pdf(invoice):
        if not invoice.receipt_pdf:
            messagebox.showerror("Invoice PDF", invoice.receipt_error or "The PDF was not created.")
            return
        webbrowser.open(Path(invoice.receipt_pdf).resolve().as_uri())

    def refresh(self):
        self.draw_cart()
