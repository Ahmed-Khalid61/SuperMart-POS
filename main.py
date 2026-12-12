"""Application entry point and window navigation."""

from datetime import datetime
import tkinter as tk
from tkinter import messagebox, ttk

import customtkinter as ctk

from database import Database
from exceptions import AuthenticationError
from service import FreshMartService
from ui_cashier import POSPage
from ui_inventory import WarehousePage
from ui_manager import ManagerPage
from utils import BG, DARK, GREEN, LIGHT, MUTED, RED, button, label

ctk.set_appearance_mode("light")
ctk.set_default_color_theme("green")

PAGES = {"POS": POSPage, "Warehouse": WarehousePage, "Manager": ManagerPage}
ACCESS = {"manager": tuple(PAGES), "warehouse": ("Warehouse",), "cashier": ("POS",)}


class FreshMartApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.database = Database()
        self.service = FreshMartService(self.database)
        self.user, self._timer = None, None
        self.title("FreshMart POS")
        self.geometry("1280x760")
        self.minsize(1100, 680)
        self.configure(fg_color=BG)
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("Treeview", rowheight=28, font=("Segoe UI", 11),
                        background="white", fieldbackground="white")
        style.configure("Treeview.Heading", font=("Segoe UI", 11, "bold"),
                        background=LIGHT, foreground=GREEN)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.show_login()

    def clear(self):
        if self._timer:
            try:
                self.after_cancel(self._timer)
            except tk.TclError:
                pass
            self._timer = None
        for widget in self.winfo_children():
            widget.destroy()

    def show_login(self):
        self.clear()
        self.user = None
        card = ctk.CTkFrame(self, fg_color="white", corner_radius=14, width=390, height=450)
        card.place(relx=.5, rely=.5, anchor="center")
        card.pack_propagate(False)
        label(card, "FreshMart POS", 26, GREEN, True).pack(pady=(34, 2))
        label(card, "Sign in to continue", 13, MUTED).pack(pady=(0, 22))
        self.username = ctk.CTkEntry(card, placeholder_text="Username", height=42, width=300)
        self.username.pack(pady=6)
        manager = next((u.username for u in self.service.get_users() if u.role == "manager"), "manager")
        self.username.insert(0, manager)
        self.password = ctk.CTkEntry(card, placeholder_text="Password", show="*", height=42, width=300)
        self.password.pack(pady=6)
        self.login_error = label(card, "", 12, RED)
        self.login_error.pack(pady=4)
        ctk.CTkButton(card, text="Login", height=44, width=300, command=self.login).pack(pady=8)
        label(card, "Default accounts: manager / store / cashier · Password: 1234", 11, MUTED).pack(pady=10)
        self.username.bind("<Return>", lambda _e: self.password.focus_set())
        self.password.bind("<Return>", lambda _e: self.login())

    def login(self):
        try:
            username, password = self.username.get(), self.password.get()
            self.user = self.service.authenticate(username, password)
            self.show_main()
        except AuthenticationError as error:
            self.login_error.configure(text=str(error))
            self.password.delete(0, "end")

    def show_main(self):
        self.clear()
        top = ctk.CTkFrame(self, height=60, fg_color=DARK, corner_radius=0)
        top.pack(fill="x")
        top.pack_propagate(False)
        label(top, "FreshMart POS", 22, "white", True).pack(side="left", padx=24)
        button(top, "Logout", self.show_login, RED, 90).pack(side="right", padx=20)
        label(top, f"{self.user.name} ({self.user.role})", 13, "white").pack(side="right", padx=10)
        self.clock = label(top, "", 13, "#D7EBDD")
        self.clock.pack(side="right", padx=20)
        side = ctk.CTkFrame(self, width=170, fg_color=DARK, corner_radius=0)
        side.pack(fill="y", side="left")
        side.pack_propagate(False)
        self.area = ctk.CTkFrame(self, fg_color=BG, corner_radius=0)
        self.area.pack(fill="both", expand=True, side="left")
        self.pages, self.buttons = {}, {}
        for name in ACCESS[self.user.role]:
            page = PAGES[name](self.area, self)
            page.place(relx=0, rely=0, relwidth=1, relheight=1)
            self.pages[name] = page
            nav = ctk.CTkButton(side, text=name, height=48, anchor="w", fg_color="transparent",
                                hover_color="#267747", command=lambda n=name: self.go(n))
            nav.pack(fill="x", padx=10, pady=4)
            self.buttons[name] = nav
        self.go(next(iter(self.pages)))
        self.tick()

    def go(self, name):
        for key, nav in self.buttons.items():
            nav.configure(fg_color="#238448" if key == name else "transparent")
        self.pages[name].tkraise()
        self.pages[name].refresh()

    def refresh_pages(self):
        for page in self.pages.values():
            page.refresh()

    def tick(self):
        if self.winfo_exists() and self.clock.winfo_exists():
            self.clock.configure(text=datetime.now().strftime("%d %b %Y   %H:%M:%S"))
            self._timer = self.after(1000, self.tick)

    def close(self):
        if self._timer:
            try:
                self.after_cancel(self._timer)
            except tk.TclError:
                pass
        self.service.close()
        self.destroy()


if __name__ == "__main__":
    FreshMartApp().mainloop()
