"""Default demo records used to seed the local SQLite database."""

PRODUCTS = [
    {"sku": "MK001", "name": "Fresh Milk", "category": "Dairy", "price": 1.50, "stock": 48},
    {"sku": "BR001", "name": "Bread", "category": "Bakery", "price": 1.00, "stock": 12},
    {"sku": "AP001", "name": "Apples", "category": "Fruits", "price": 2.00, "stock": 60},
    {"sku": "EG001", "name": "Eggs", "category": "Dairy", "price": 3.00, "stock": 9},
    {"sku": "RI001", "name": "Rice", "category": "Grocery", "price": 2.50, "stock": 35},
    {"sku": "OI001", "name": "Olive Oil", "category": "Grocery", "price": 4.00, "stock": 6},
    {"sku": "OR001", "name": "Orange Juice", "category": "Drinks", "price": 2.75, "stock": 40},
    {"sku": "CH001", "name": "Cheese", "category": "Dairy", "price": 3.50, "stock": 22},
    {"sku": "CK001", "name": "Cookies", "category": "Snacks", "price": 1.80, "stock": 4},
    {"sku": "CL001", "name": "Cleaner", "category": "Cleaning", "price": 5.00, "stock": 18},
]

# These are local demo accounts. Change their passwords from the Manager screen.
USERS = [
    {"username": "manager", "name": "Manager", "role": "manager", "password": "1234"},
    {"username": "store", "name": "Warehouse Keeper", "role": "warehouse", "password": "1234"},
    {"username": "cashier", "name": "Cashier", "role": "cashier", "password": "1234"},
]

TAX_RATE = 0.14
