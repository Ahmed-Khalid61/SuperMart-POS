"""Invoice math and reports; SQL persistence stays in database.py."""

import csv
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

from data import TAX_RATE
from exceptions import ValidationError
from models import DailySummary, Invoice


def calculate_invoice(items, discount_percent=0, tax_rate=TAX_RATE):
    if not 0 <= discount_percent <= 100:
        raise ValidationError("Discount must be from 0 to 100%.")
    subtotal = round(sum(item.total for item in items), 2)
    discount = round(subtotal * discount_percent / 100, 2)
    tax = round((subtotal - discount) * tax_rate, 2)
    return Invoice(0, datetime.now().isoformat(timespec="seconds"), "", "",
                    list(items), subtotal, discount, tax, round(subtotal - discount + tax, 2))


class Analytics:
    def __init__(self, service):
        self.service = service

    def daily_summary(self):
        today = date.today().isoformat()
        sales = [sale for sale in self.service.get_sales(10000) if sale.created_at[:10] == today]
        sale_ids = {sale.id for sale in sales}
        items = [item for item in self.service.get_sale_items() if item.sale_id in sale_ids]
        total = sum(sale.total for sale in sales)
        return DailySummary(total, len(sales), sum(i.quantity for i in items),
                            total / len(sales) if sales else 0)

    def top_products(self, limit=5):
        today = date.today().isoformat()
        sales = [sale for sale in self.service.get_sales(10000) if sale.created_at[:10] == today]
        sale_ids = {sale.id for sale in sales}
        totals = defaultdict(lambda: [0, 0.0])
        for item in self.service.get_sale_items():
            if item.sale_id in sale_ids:
                totals[item.name][0] += item.quantity
                totals[item.name][1] += item.price * item.quantity
        return sorted(
            ((name, qty, revenue) for name, (qty, revenue) in totals.items()),
            key=lambda row: row[2], reverse=True
        )[:limit]

    def export_sales_csv(self):
        folder = self.service.reports_dir
        folder.mkdir(exist_ok=True)
        path = folder / f"sales_{datetime.now():%Y%m%d_%H%M%S}.csv"
        with path.open("w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.writer(stream)
            writer.writerow(("Receipt", "Date", "Cashier", "Method", "Subtotal", "Discount", "Tax", "Total"))
            writer.writerows(
                (s.id, s.created_at, s.cashier, s.method, s.subtotal, s.discount, s.tax, s.total)
                for s in self.service.get_sales(50000)
            )
        return path
