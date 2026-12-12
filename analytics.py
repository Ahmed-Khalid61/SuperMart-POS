import csv
from datetime import date, datetime

from data import TAX_RATE
from exceptions import ValidationError
from models import DailySummary, Invoice


def calculate_invoice(items, discount_percent=0, tax_rate=TAX_RATE):
    if not 0 <= discount_percent <= 100:
        raise ValidationError("Discount must be from 0 to 100%.")
    items = list(items)
    subtotal = 0
    for item in items:
        subtotal += item.total
    subtotal = round(subtotal, 2)
    discount = round(subtotal * discount_percent / 100, 2)
    tax = round((subtotal - discount) * tax_rate, 2)
    total = round(subtotal - discount + tax, 2)
    created_at = datetime.now().isoformat(timespec="seconds")
    return Invoice(0, created_at, "", "", items, subtotal, discount, tax, total)

class Analytics:
    def __init__(self, service):
        self.service = service

    def daily_summary(self):
        today = date.today().isoformat()
        sale_ids = set()
        count = 0
        total = 0
        for sale in self.service.get_sales(10000):
            if sale.created_at[:10] == today:
                sale_ids.add(sale.id)
                count += 1
                total += sale.total

        quantity = 0
        for item in self.service.get_sale_items():
            if item.sale_id in sale_ids:
                quantity += item.quantity
        if count > 0:
            average = total / count
        else:
            average = 0
        return DailySummary(round(total, 2), count, quantity, average)

    def top_products(self, limit=5):
        today = date.today().isoformat()
        sale_ids = set()
        for sale in self.service.get_sales(10000):
            if sale.created_at[:10] == today:
                sale_ids.add(sale.id)
        totals = {}
        for item in self.service.get_sale_items():
            if item.sale_id in sale_ids:
                if item.name not in totals:
                    totals[item.name] = [0, 0.0]
                totals[item.name][0] += item.quantity
                totals[item.name][1] += item.price * item.quantity
        rows = []
        for name in totals:
            quantity = totals[name][0]
            revenue = totals[name][1]
            rows.append((name, quantity, revenue))
        rows.sort(key=lambda row: row[2], reverse=True)
        return rows[:limit]

    def export_sales_csv(self):
        folder = self.service.reports_dir
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"sales_{datetime.now():%Y%m%d_%H%M%S}.csv"

        with path.open("w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.writer(stream)
            writer.writerow(("Receipt", "Date", "Cashier", "Method",
                            "Subtotal", "Discount", "Tax", "Total"))
            for sale in self.service.get_sales(50000):
                writer.writerow((sale.id, sale.created_at, sale.cashier, sale.method,
                                sale.subtotal, sale.discount, sale.tax, sale.total))

        return path