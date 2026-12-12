"""Create a printable A4 invoice using only Python's standard library."""

from pathlib import Path

from utils import money


PAGE_W, PAGE_H = 595.28, 841.89
LEFT, RIGHT = 42, 553
GREEN = (23, 107, 56)
DARK = (16, 75, 43)
PALE = (231, 245, 233)
MUTED = (100, 113, 107)


def _color(rgb):
    return " ".join(f"{part / 255:.3f}" for part in rgb)


def _literal(value):
    raw = str(value).encode("cp1252", "replace")
    return b"(" + raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)") + b")"


def _text(commands, x, y, value, size=9, color=(25, 35, 30), bold=False, right=False):
    value = str(value)
    if right:
        x -= len(value) * size * (0.54 if bold else 0.51)
    font = b"/F2" if bold else b"/F1"
    commands.extend([
        b"BT " + font + f" {size} Tf {_color(color)} rg 1 0 0 1 {x:.2f} {y:.2f} Tm ".encode("ascii")
        + _literal(value) + b" Tj ET\n"
    ])


def _rect(commands, x, y, width, height, color):
    commands.append(f"{_color(color)} rg {x:.2f} {y:.2f} {width:.2f} {height:.2f} re f\n".encode("ascii"))


def _line(commands, x1, y1, x2, y2, color=(220, 229, 223), width=.5):
    commands.append(f"{_color(color)} RG {width} w {x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S\n".encode("ascii"))


def _begin_page(commands, invoice, page_number):
    _rect(commands, LEFT, 738, RIGHT - LEFT, 62, DARK)
    _text(commands, PAGE_W / 2, 773, "FRESHMART", 22, (255, 255, 255), True, True)
    _text(commands, PAGE_W / 2, 750, "SALES INVOICE", 9, (215, 235, 221), False, True)

    _rect(commands, LEFT, 670, RIGHT - LEFT, 48, PALE)
    _line(commands, LEFT, 670, RIGHT, 670, (201, 223, 206))
    labels = [(52, "INVOICE", f"#{invoice.id:06d}"),
                (178, "DATE", invoice.created_at.replace("T", " ")[:22]),
                (341, "CASHIER", invoice.cashier[:22]),
                (454, "PAYMENT", invoice.method[:14])]
    for x, heading, value in labels:
        _text(commands, x, 699, heading, 8, MUTED, True)
        _text(commands, x, 681, value, 9)

    _rect(commands, LEFT + 8, 631, RIGHT - LEFT - 8, 25, GREEN)
    _text(commands, 50, 640, "Product", 9, (255, 255, 255), True)
    _text(commands, 276, 640, "SKU", 9, (255, 255, 255), True)
    _text(commands, 384, 640, "Qty", 9, (255, 255, 255), True, True)
    _text(commands, 467, 640, "Unit price", 9, (255, 255, 255), True, True)
    _text(commands, 545, 640, "Amount", 9, (255, 255, 255), True, True)


def _footer(commands, page_number):
    _line(commands, LEFT, 35, RIGHT, 35, (220, 229, 223))
    _text(commands, PAGE_W / 2, 20, f"FreshMart POS  |  Page {page_number}", 8, MUTED, False, True)


def _make_pdf(page_streams, title):
    objects = [None, None,
                b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
                b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"]
    page_ids = []
    for stream in page_streams:
        page_id = len(objects) + 1
        stream_id = page_id + 1
        page_ids.append(page_id)
        objects.extend([None, b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"\nendstream"])
        objects[page_id - 1] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_W:.2f} {PAGE_H:.2f}] "
            f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {stream_id} 0 R >>"
        ).encode("ascii")
    objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    kids = b" ".join(f"{page_id} 0 R".encode("ascii") for page_id in page_ids)
    objects[1] = b"<< /Type /Pages /Kids [" + kids + b"] /Count " + str(len(page_ids)).encode("ascii") + b" >>"

    output = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for number, body in enumerate(objects, 1):
        offsets.append(len(output))
        output.extend(f"{number} 0 obj\n".encode("ascii") + body + b"\nendobj\n")
    xref = len(output)
    output.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for offset in offsets[1:]:
        output.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    safe_title = title.encode("cp1252", "replace").decode("cp1252")
    output.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R /Info << /Title {_literal(safe_title).decode('cp1252')} >> >>\n"
        f"startxref\n{xref}\n%%EOF\n".encode("cp1252")
    )
    return bytes(output)


def build_invoice_pdf(invoice, path):
    """Write an A4 PDF invoice and return its path."""
    path = Path(path)
    page_streams, commands, page = [], [], 1
    _begin_page(commands, invoice, page)
    y = 615
    for index, item in enumerate(invoice.items):
        if y < 95:
            _footer(commands, page)
            page_streams.append(b"".join(commands))
            commands, page = [], page + 1
            _begin_page(commands, invoice, page)
            y = 615
        if index % 2:
            _rect(commands, LEFT + 8, y - 7, RIGHT - LEFT - 8, 24, (245, 248, 246))
        _text(commands, 50, y, item.name[:36], 9)
        _text(commands, 276, y, item.sku[:16], 9)
        _text(commands, 384, y, item.quantity, 9, right=True)
        _text(commands, 467, y, money(item.price), 9, right=True)
        _text(commands, 545, y, money(item.total), 9, right=True)
        _line(commands, LEFT + 8, y - 8, RIGHT, y - 8)
        y -= 25

    totals = [("Subtotal", money(invoice.subtotal)),
                ("Discount", f"-{money(invoice.discount)}"),
                ("Tax (14%)", money(invoice.tax))]
    if invoice.cash_received is not None:
        totals += [("Cash received", money(invoice.cash_received)), ("Change", money(invoice.change))]
    if y < 145 + 26 * len(totals):
        _footer(commands, page)
        page_streams.append(b"".join(commands))
        commands, page = [], page + 1
        _begin_page(commands, invoice, page)
        y = 615
    y -= 12
    for label, amount in totals:
        _text(commands, 420, y, label, 9, MUTED)
        _text(commands, 545, y, amount, 9, MUTED, right=True)
        _line(commands, 410, y - 8, RIGHT - 8, y - 8)
        y -= 26
    _rect(commands, 410, y - 4, RIGHT - 8 - 410, 27, GREEN)
    _text(commands, 420, y + 5, "TOTAL PAID", 10, (255, 255, 255), True)
    _text(commands, 545, y + 5, money(invoice.total), 12, (255, 255, 255), True, True)
    _text(commands, LEFT + 8, 95, "Thank you for shopping with FreshMart", 9, MUTED)
    _footer(commands, page)
    page_streams.append(b"".join(commands))

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_make_pdf(page_streams, f"FreshMart invoice {invoice.id}"))
    return path
