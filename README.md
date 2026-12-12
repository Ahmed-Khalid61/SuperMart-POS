# FreshMart POS — layered version

## Files

- **Presentation:** `main.py`, `ui_cashier.py`, `ui_inventory.py`, `ui_manager.py`
- **Business:** `models.py`, `service.py`, `analytics.py`, `utils.py`, `exceptions.py`, `receipt_pdf.py`
- **Data:** `database.py`, `data.py`, `supermarket.db`, `receipts/`, `reports/`

The UI calls `service.py` for application actions. It validates inputs, applies checkout and stock rules, builds models and reports, then asks `database.py` to persist data. `database.py` contains SQLite queries and transactions only; it does not import the UI or calculate business rules.

## Run on Windows

Keep the files together, open PowerShell in this folder, then run:

```powershell
python -m pip install -r requirements.txt
python main.py
```

The supplied database keeps its existing user accounts and passwords. In a new empty database, the starter accounts are `manager`, `store`, and `cashier`; their initial password is `1234`.

The supplied `supermarket.db` is a copy of the project's existing database. Keep it beside `database.py` to retain products and sales. New sales write a receipt under `receipts/`; the Manager screen exports CSV files under `reports/`.

The Warehouse screen displays expiry dates and marks expired or soon-to-expire stock. Existing products without a recorded date show `Not set`; use **Set expiry** to enter their real dates. Newly added products require an expiry date in `YYYY-MM-DD` format. The dates used only when seeding an empty demo database are examples; replace them with the dates printed on the products.

After a successful payment, an invoice window shows the items, discount, 14% tax, total, cash received, and change. A print-ready A4 PDF and a text copy are saved under `receipts/`; choose **Open PDF / Print** in the invoice window, then print from your PDF viewer.

Card checkout is a local demo confirmation and does not charge a real card.
