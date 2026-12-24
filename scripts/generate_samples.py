#!/usr/bin/env python3
"""
Deterministic synthetic sample document generator for DocuMind-AI (A5).

Generates copyright-free, non-sensitive sample financial documents in `data/samples/`:
  1. invoice_acme_clean.pdf        — Clean digital PDF invoice (subtotal 1200 + tax 120 = 1320 USD)
  2. invoice_acme_ledger.xlsx      — Matching multi-sheet Excel ledger for PDF-vs-Excel reconciliation
  3. invoice_math_mismatch.pdf     — Digital PDF with intentional arithmetic mismatch (subtotal 500 + tax 50 != 600)
  4. invoice_northwind_services.csv — Clean CSV invoice
  5. receipt_scanned_sample.png    — High-contrast synthetic PNG receipt image
  6. invoice_multipage_sample.tiff — 2-frame synthetic TIFF document

Usage:
  backend/.venv/bin/python scripts/generate_samples.py
"""
from __future__ import annotations

import csv
from pathlib import Path

from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLES_DIR = REPO_ROOT / "data" / "samples"


def _build_pdf_invoice(
    output_path: Path,
    *,
    invoice_number: str,
    invoice_date: str,
    due_date: str,
    supplier: str,
    supplier_addr: str,
    customer: str,
    customer_addr: str,
    items: list[tuple[str, str, str, str]],
    subtotal: str,
    tax: str,
    total: str,
    currency: str = "USD",
    note: str = "",
) -> None:
    doc = SimpleDocTemplate(str(output_path), pagesize=letter)
    styles = getSampleStyleSheet()
    story = [
        Paragraph(f"<b>INVOICE {invoice_number}</b>", styles["Title"]),
        Spacer(1, 8),
        Paragraph(f"<b>Supplier:</b> {supplier} — {supplier_addr}", styles["Normal"]),
        Paragraph(f"<b>Bill To:</b> {customer} — {customer_addr}", styles["Normal"]),
        Paragraph(
            f"<b>Invoice Date:</b> {invoice_date} &nbsp;&nbsp; <b>Due Date:</b> {due_date} &nbsp;&nbsp; <b>Currency:</b> {currency}",
            styles["Normal"],
        ),
        Spacer(1, 14),
    ]

    table_data = [["Description", "Quantity", "Unit Price", "Amount"]] + [list(row) for row in items]
    table_data.extend([
        ["", "", "Subtotal", subtotal],
        ["", "", "Tax (10%)", tax],
        ["", "", "Total Due", total],
    ])

    tbl = Table(table_data, colWidths=[240, 70, 90, 90])
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
        ("FONTNAME", (2, -1), (-1, -1), "Helvetica-Bold"),
        ("BACKGROUND", (2, -1), (-1, -1), colors.HexColor("#e2e8f0")),
    ]))
    story.append(tbl)

    if note:
        story.append(Spacer(1, 12))
        story.append(Paragraph(f"<i>Note: {note}</i>", styles["Normal"]))

    doc.build(story)


def generate_clean_pdf() -> Path:
    path = SAMPLES_DIR / "invoice_acme_clean.pdf"
    _build_pdf_invoice(
        path,
        invoice_number="INV-2026-1001",
        invoice_date="2026-03-01",
        due_date="2026-03-31",
        supplier="Acme Cloud Systems Inc.",
        supplier_addr="500 Market Street, Suite 400, San Francisco, CA 94105",
        customer="Beacon Financial Analytics Ltd.",
        customer_addr="88 Harbor Way, Boston, MA 02110",
        items=[
            ("Managed Kubernetes Cluster (Monthly)", "2", "$450.00", "$900.00"),
            ("Automated Compliance Storage (10 TB)", "3", "$100.00", "$300.00"),
        ],
        subtotal="$1,200.00",
        tax="$120.00",
        total="$1,320.00",
        note="Synthetic clean invoice for DocuMind-AI extraction and reconciliation demo.",
    )
    return path


def generate_math_mismatch_pdf() -> Path:
    path = SAMPLES_DIR / "invoice_math_mismatch.pdf"
    _build_pdf_invoice(
        path,
        invoice_number="INV-2026-ERR-900",
        invoice_date="2026-03-05",
        due_date="2026-04-04",
        supplier="Summit Logistics Group",
        supplier_addr="742 Freight Blvd, Chicago, IL 60607",
        customer="Beacon Financial Analytics Ltd.",
        customer_addr="88 Harbor Way, Boston, MA 02110",
        items=[
            ("Express Freight Handling", "4", "$100.00", "$400.00"),
            ("Customs Documentation Fee", "1", "$100.00", "$100.00"),
        ],
        subtotal="$500.00",
        tax="$50.00",
        total="$600.00",  # Intentional $50 arithmetic discrepancy (expected $550.00)
        note="Synthetic test invoice containing an intentional arithmetic error ($500 + $50 != $600).",
    )
    return path


def generate_matching_xlsx() -> Path:
    path = SAMPLES_DIR / "invoice_acme_ledger.xlsx"
    wb = Workbook()

    ws_summary = wb.active
    ws_summary.title = "InvoiceSummary"
    ws_summary.append(["Field", "Value"])
    ws_summary.append(["Invoice Number", "INV-2026-1001"])
    ws_summary.append(["Invoice Date", "2026-03-01"])
    ws_summary.append(["Due Date", "2026-03-31"])
    ws_summary.append(["Supplier Name", "Acme Cloud Systems Inc."])
    ws_summary.append(["Customer Name", "Beacon Financial Analytics Ltd."])
    ws_summary.append(["Currency", "USD"])
    ws_summary.append(["Subtotal", 1200.00])
    ws_summary.append(["Tax", 120.00])
    ws_summary.append(["Total", 1320.00])

    ws_items = wb.create_sheet(title="LineItems")
    ws_items.append(["Line", "Description", "Quantity", "Unit Price", "Amount"])
    ws_items.append([1, "Managed Kubernetes Cluster (Monthly)", 2, 450.00, 900.00])
    ws_items.append([2, "Automated Compliance Storage (10 TB)", 3, 100.00, 300.00])

    wb.save(path)
    return path


def generate_csv_invoice() -> Path:
    path = SAMPLES_DIR / "invoice_northwind_services.csv"
    rows = [
        ["Invoice Number", "Invoice Date", "Supplier", "Customer", "Description", "Quantity", "Unit Price", "Amount", "Subtotal", "Tax", "Total", "Currency"],
        ["INV-2026-2040", "2026-03-10", "Northwind Security Advisors", "Beacon Financial Analytics Ltd.", "Annual Penetration Test", "1", "2500.00", "2500.00", "3000.00", "300.00", "3300.00", "USD"],
        ["INV-2026-2040", "2026-03-10", "Northwind Security Advisors", "Beacon Financial Analytics Ltd.", "SOC2 Readiness Workshop", "2", "250.00", "500.00", "3000.00", "300.00", "3300.00", "USD"],
    ]
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerows(rows)
    return path


def _render_text_image(lines: list[str], size: tuple[int, int] = (900, 520)) -> Image.Image:
    img = Image.new("RGB", size, color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 20)
    except OSError:
        font = ImageFont.load_default()

    y = 32
    for line in lines:
        draw.text((36, y), line, fill=(15, 23, 42), font=font)
        y += 34
    return img


def generate_png_receipt() -> Path:
    path = SAMPLES_DIR / "receipt_scanned_sample.png"
    lines = [
        "SYNTHETIC RECEIPT — METRO OFFICE SUPPLY CO.",
        "Receipt / Invoice #: REC-2026-5512",
        "Date: 2026-03-12   Currency: USD",
        "Customer: Beacon Financial Analytics Ltd.",
        "---------------------------------------------",
        "1. Ergonomic Desk Lamp     x2  @ $45.00 = $90.00",
        "2. Thermal Paper Rolls     x4  @ $15.00 = $60.00",
        "---------------------------------------------",
        "Subtotal: $150.00",
        "Tax (8%):  $12.00",
        "TOTAL:    $162.00",
    ]
    img = _render_text_image(lines)
    img.save(path, format="PNG")
    return path


def generate_multipage_tiff() -> Path:
    path = SAMPLES_DIR / "invoice_multipage_sample.tiff"
    page1 = _render_text_image([
        "MULTIPAGE INVOICE — PAGE 1 OF 2",
        "Invoice Number: INV-2026-TIFF-01",
        "Supplier: Horizon Print & Imaging LLC",
        "Customer: Beacon Financial Analytics Ltd.",
        "Date: 2026-03-14   Due: 2026-04-13",
        "Item 1: High-Speed Scanner Lease  x1 = $400.00",
    ])
    page2 = _render_text_image([
        "MULTIPAGE INVOICE — PAGE 2 OF 2",
        "Invoice Number: INV-2026-TIFF-01 (Continued)",
        "Item 2: Maintenance Contract      x1 = $100.00",
        "Subtotal: $500.00",
        "Tax (10%): $50.00",
        "Total Due: $550.00 USD",
    ])
    page1.save(path, format="TIFF", compression="tiff_deflate", save_all=True, append_images=[page2])
    return path


def main() -> None:
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    generated = [
        generate_clean_pdf(),
        generate_math_mismatch_pdf(),
        generate_matching_xlsx(),
        generate_csv_invoice(),
        generate_png_receipt(),
        generate_multipage_tiff(),
    ]
    print(f"Generated {len(generated)} synthetic sample files in {SAMPLES_DIR}:")
    for p in generated:
        print(f"  - {p.name} ({p.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
