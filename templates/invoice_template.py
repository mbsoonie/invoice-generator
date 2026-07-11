"""python-docx composition module mirroring the approved Soonie invoice layout
(reference: Soonie_AG_Invoice_HeyLight_AG_30pct.docx)."""

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Emu, Pt, RGBColor

PAGE_WIDTH = Emu(7560310)
PAGE_HEIGHT = Emu(10692130)
MARGIN_LR = Emu(635000)
MARGIN_TB = Emu(571500)

COLOR_TEXT = RGBColor(0x1A, 0x1A, 0x1A)
COLOR_LABEL = RGBColor(0x66, 0x66, 0x66)
COLOR_WHITE = RGBColor(0xFF, 0xFF, 0xFF)

FILL_HEADER = "2E2E2E"
FILL_ROW = "F7F7F7"
FILL_TOTAL = "EFEFEF"

BORDER_SIDES = ("top", "left", "bottom", "right", "insideH", "insideV")


def _set_cell_background(cell, hex_color):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_color)
    tcPr.append(shd)


def _set_table_borders(table, sz=4, color="auto"):
    tblPr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for side in BORDER_SIDES:
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), str(sz))
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), color)
        borders.append(el)
    tblPr.append(borders)


def _style_run(run, bold=None, size_pt=None, color=None):
    if bold is not None:
        run.bold = bold
    if size_pt is not None:
        run.font.size = Pt(size_pt)
    if color is not None:
        run.font.color.rgb = color


def _add_run(paragraph, text, **kwargs):
    run = paragraph.add_run(text)
    _style_run(run, **kwargs)
    return run


def _add_para(container, text="", **kwargs):
    p = container.add_paragraph()
    if text:
        _add_run(p, text, **kwargs)
    return p


def _spaced_para(container, text, space_before=None, space_after=None, **kwargs):
    p = _add_para(container, text, **kwargs)
    if space_before is not None:
        p.paragraph_format.space_before = Pt(space_before)
    if space_after is not None:
        p.paragraph_format.space_after = Pt(space_after)
    return p


def _fill_party_cell(cell, label, legal_name, address_lines, extra_lines):
    cell.paragraphs[0].text = ""
    _add_run(cell.paragraphs[0], label, bold=True, size_pt=9, color=COLOR_LABEL)
    _add_para(cell, legal_name, bold=True, size_pt=11, color=COLOR_TEXT)
    for line in address_lines:
        _add_para(cell, line, color=COLOR_TEXT)
    for line in extra_lines:
        _add_para(cell, line, color=COLOR_TEXT)


def _fill_info_cell(cell, label, value):
    cell.paragraphs[0].text = ""
    _add_run(cell.paragraphs[0], label, bold=True, size_pt=9, color=COLOR_LABEL)
    _add_para(cell, value, color=COLOR_TEXT)


def build_invoice(data: dict) -> Document:
    """Build a Soonie AG invoice Document from a plain data dict.

    Expected shape of `data`:
      soonie: {legal_name, address_lines, register_number, vat_number, email}
      counterpart: {legal_name, address_lines, attn, email}
      concerns: str
      invoice_no, invoice_date, due_date_text, reference_text: str
      line_items: [{description, reference, amount_formatted}]
      currency: str
      subtotal_formatted, vat_label, vat_amount_formatted, total_due_formatted: str
      payment_terms_text: str
      bank: {account_holder, bank_name, iban, swift_bic}
      payment_reference, footer_contact_email: str
    """
    doc = Document()
    section = doc.sections[0]
    section.page_width = PAGE_WIDTH
    section.page_height = PAGE_HEIGHT
    section.left_margin = MARGIN_LR
    section.right_margin = MARGIN_LR
    section.top_margin = MARGIN_TB
    section.bottom_margin = MARGIN_TB

    title = _add_para(doc, "INVOICE", bold=True, size_pt=20, color=COLOR_TEXT)
    title.paragraph_format.space_after = Pt(15)

    # From / Bill To
    party_table = doc.add_table(rows=1, cols=2)
    _set_table_borders(party_table)
    soonie = data["soonie"]
    counterpart = data["counterpart"]
    soonie_extra = []
    if soonie.get("register_number"):
        soonie_extra.append(f"Companies Register No.: {soonie['register_number']}")
    if soonie.get("vat_number"):
        soonie_extra.append(f"VAT No.: {soonie['vat_number']}")
    soonie_extra.append(f"Email: {soonie['email']}")
    _fill_party_cell(
        party_table.rows[0].cells[0],
        "From",
        soonie["legal_name"],
        soonie["address_lines"],
        soonie_extra,
    )
    bill_to_extra = []
    if counterpart.get("attn"):
        bill_to_extra.append(f"Attn: {counterpart['attn']}")
    if counterpart.get("email"):
        bill_to_extra.append(f"Email: {counterpart['email']}")
    _fill_party_cell(
        party_table.rows[0].cells[1],
        "Bill To",
        counterpart["legal_name"],
        counterpart["address_lines"],
        bill_to_extra,
    )

    _spaced_para(doc, "", space_before=15, space_after=15)

    # Invoice info bar
    info_table = doc.add_table(rows=1, cols=4)
    _set_table_borders(info_table)
    _fill_info_cell(info_table.rows[0].cells[0], "Invoice No.", data["invoice_no"])
    _fill_info_cell(info_table.rows[0].cells[1], "Invoice Date", data["invoice_date"])
    _fill_info_cell(info_table.rows[0].cells[2], "Due Date", data["due_date_text"])
    _fill_info_cell(info_table.rows[0].cells[3], "Reference", data["reference_text"])

    _spaced_para(doc, "", space_before=10)
    _spaced_para(doc, data["concerns"], space_after=15, size_pt=9.5, color=COLOR_TEXT)

    # Line items
    items_table = doc.add_table(rows=1 + len(data["line_items"]), cols=3)
    _set_table_borders(items_table)
    header_cells = items_table.rows[0].cells
    for cell, text in zip(header_cells, ("Description", "Reference", f"Amount ({data['currency']})")):
        _set_cell_background(cell, FILL_HEADER)
        cell.paragraphs[0].text = ""
        _add_run(cell.paragraphs[0], text, bold=True, color=COLOR_WHITE)
    for row, item in zip(items_table.rows[1:], data["line_items"]):
        for cell in row.cells:
            _set_cell_background(cell, FILL_ROW)
        row.cells[0].paragraphs[0].text = ""
        _add_run(row.cells[0].paragraphs[0], item["description"], size_pt=9.5, color=COLOR_TEXT)
        row.cells[1].paragraphs[0].text = ""
        _add_run(row.cells[1].paragraphs[0], item["reference"], size_pt=9.5, color=COLOR_TEXT)
        row.cells[2].paragraphs[0].text = ""
        _add_run(row.cells[2].paragraphs[0], item["amount_formatted"], size_pt=9.5, color=COLOR_TEXT)

    _spaced_para(doc, "", space_before=10)

    # Totals
    totals_table = doc.add_table(rows=3, cols=3)
    _set_table_borders(totals_table)
    totals_rows = [
        ("Subtotal", data["subtotal_formatted"], False),
        (data["vat_label"], data["vat_amount_formatted"], False),
        ("Total Due", data["total_due_formatted"], True),
    ]
    for row, (label, value, is_total) in zip(totals_table.rows, totals_rows):
        row.cells[0].paragraphs[0].text = ""
        if is_total:
            for cell in row.cells:
                _set_cell_background(cell, FILL_TOTAL)
        size_pt = 11 if is_total else 9.5
        row.cells[1].paragraphs[0].text = ""
        _add_run(row.cells[1].paragraphs[0], label, bold=True, size_pt=size_pt, color=COLOR_TEXT)
        row.cells[2].paragraphs[0].text = ""
        _add_run(row.cells[2].paragraphs[0], value, bold=is_total, size_pt=size_pt, color=COLOR_TEXT)

    _spaced_para(doc, "", space_before=20)

    _spaced_para(doc, "Payment Terms", space_after=5, bold=True, color=COLOR_TEXT)
    _spaced_para(doc, data["payment_terms_text"], space_after=10, size_pt=9.5, color=COLOR_TEXT)

    _spaced_para(doc, "Bank Details", space_after=5, bold=True, color=COLOR_TEXT)
    bank = data["bank"]
    _add_para(doc, f"Account Holder: {bank['account_holder']}", color=COLOR_TEXT)
    _add_para(doc, f"Bank: {bank['bank_name']}", color=COLOR_TEXT)
    _add_para(doc, f"IBAN: {bank['iban']}", color=COLOR_TEXT)
    _add_para(doc, f"SWIFT/BIC: {bank['swift_bic']}", color=COLOR_TEXT)
    _spaced_para(doc, f"Payment Reference: {data['payment_reference']}", space_after=15, color=COLOR_TEXT)

    _add_para(
        doc,
        f"Please remit payment quoting the invoice number above. For any questions "
        f"regarding this invoice, please contact {data['footer_contact_email']}.",
        size_pt=9,
        color=COLOR_TEXT,
    )

    return doc
