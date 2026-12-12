"""Shared formatting and compact Tkinter helpers."""

GREEN, DARK, LIGHT, BG = "#176B38", "#104B2B", "#E7F5E9", "#F3F6F4"
RED, GRAY, MUTED, TEXT = "#E54848", "#64716B", "#77847B", "#17251C"


def money(value):
    return f"${value:,.2f}"


def label(parent, text, size=13, color=TEXT, bold=False):
    import customtkinter as ctk
    return ctk.CTkLabel(parent, text=text, text_color=color,
                        font=("Segoe UI", size, "bold" if bold else "normal"))


def button(parent, text, command, color=GREEN, width=110):
    import customtkinter as ctk
    hover = {GREEN: DARK, RED: "#C23A3A", GRAY: "#4F5B55"}.get(color, DARK)
    return ctk.CTkButton(parent, text=text, command=command, width=width, height=38,
                            fg_color=color, hover_color=hover, font=("Segoe UI", 13, "bold"))


def table(parent, columns, widths, left=(), expand=True, height=None):
    import customtkinter as ctk
    from tkinter import ttk
    frame = ctk.CTkFrame(parent, fg_color="white", corner_radius=10)
    frame.pack(fill="both", expand=expand, pady=(8, 0))
    tree = ttk.Treeview(frame, columns=columns, show="headings", selectmode="browse")
    if height:
        tree.configure(height=height)
    for index, (name, width) in enumerate(zip(columns, widths)):
        tree.heading(name, text=name)
        tree.column(name, width=width, anchor="w" if index == 0 or name in left else "e",
                    stretch=index == 0)
    scroll = ttk.Scrollbar(frame, command=tree.yview)
    tree.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    tree.pack(fill="both", expand=True, padx=2, pady=2)
    tree.tag_configure("low", foreground="#D88A06")
    tree.tag_configure("out", foreground=RED)
    tree.tag_configure("expired", foreground=RED)
    tree.tag_configure("soon", foreground="#D88A06")
    return tree


def fill(tree, rows):
    tree.delete(*tree.get_children())
    for row_id, values, tag in rows:
        tree.insert("", "end", iid=str(row_id), values=values, tags=(tag,) if tag else ())


def selected(tree):
    rows = tree.selection()
    return rows[0] if rows else None


def stat_cards(parent, titles):
    import customtkinter as ctk
    row = ctk.CTkFrame(parent, fg_color="transparent")
    row.pack(fill="x", pady=(0, 10))
    result = {}
    for title in titles:
        card = ctk.CTkFrame(row, fg_color="white", corner_radius=12)
        card.pack(side="left", fill="x", expand=True, padx=(0, 8))
        label(card, title, 12, MUTED).pack(anchor="w", padx=14, pady=(10, 0))
        result[title] = label(card, "-", 22, DARK, True)
        result[title].pack(anchor="w", padx=14, pady=(0, 10))
    return result
