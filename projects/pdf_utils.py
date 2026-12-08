from io import BytesIO
from pathlib import Path
from decimal import Decimal, InvalidOperation

from django.core.files.base import ContentFile
from pypdf import PdfReader, PdfWriter
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import Paragraph, Table, TableStyle
from reportlab.pdfgen import canvas


# Keep the original, approved company letterheads as PDF page backgrounds.
# Place both supplied PDFs in this directory without editing their contents:
#   projects/letterheads/LETTERHEAD CRUDOPS.pdf
#   projects/letterheads/BILL LETTERHEAD CRUDOPS.pdf
LETTERHEAD_DIR = Path(__file__).resolve().parent / "letterheads"
INVOICE_LETTERHEAD = LETTERHEAD_DIR / "LETTERHEAD CRUDOPS.pdf"
BILL_LETTERHEAD = LETTERHEAD_DIR / "BILL LETTERHEAD CRUDOPS.pdf"

# The blank content area on the supplied A4 letterheads is between the
# horizontal line below the header and the authorized-signatory panel.
TABLE_LEFT = 18 * mm
TABLE_RIGHT = 192 * mm
TABLE_TOP = 650
TABLE_BOTTOM = 310


def _format_amount(amount):
    try:
        value = Decimal(str(amount))
        return f"INR {value:,.2f}"
    except (InvalidOperation, TypeError, ValueError):
        return f"INR {amount}"


def _paragraph(value, style):
    text = "-" if value is None or str(value).strip() == "" else str(value)
    return Paragraph(text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"), style)


def _build_details_table(project_name, requirement, amount, reference,
                         document_date, description, available_height):
    label_style = ParagraphStyle(
        "LetterheadLabel",
        fontName="Helvetica-Bold",
        fontSize=9,
        leading=12,
        textColor=colors.HexColor("#252525"),
        alignment=TA_LEFT,
    )
    value_style = ParagraphStyle(
        "LetterheadValue",
        fontName="Helvetica",
        fontSize=9,
        leading=12,
        textColor=colors.HexColor("#252525"),
        alignment=TA_LEFT,
        wordWrap="CJK",
    )
    header_style = ParagraphStyle(
        "LetterheadTableHeader",
        fontName="Helvetica-Bold",
        fontSize=9,
        leading=12,
        textColor=colors.white,
    )

    rows = [
        [_paragraph("PARTICULARS", header_style), _paragraph("DETAILS", header_style)],
        [_paragraph("Project", label_style), _paragraph(project_name, value_style)],
        [_paragraph("Requirement", label_style), _paragraph(requirement, value_style)],
        [_paragraph("Description", label_style), _paragraph(description, value_style)],
        [_paragraph("Amount", label_style), _paragraph(_format_amount(amount), value_style)],
        [_paragraph("Reference", label_style), _paragraph(reference, value_style)],
        [_paragraph("Date", label_style), _paragraph(document_date, value_style)],
    ]

    table = Table(
        rows,
        colWidths=[43 * mm, 131 * mm],
        hAlign="LEFT",
    )
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E7B414")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("BACKGROUND", (0, 1), (0, -1), colors.HexColor("#FFF8DF")),
        ("BACKGROUND", (1, 1), (1, -1), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.6, colors.HexColor("#D8C47B")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))

    width, height = table.wrapOn(None, TABLE_RIGHT - TABLE_LEFT, available_height)
    if height > available_height:
        # Keep the table inside the reserved blank area even for long descriptions.
        # Reduce text size and cell padding progressively before truncating content.
        for font_size, leading, padding in ((8, 10, 6), (7, 9, 4)):
            label_style.fontSize = value_style.fontSize = font_size
            label_style.leading = value_style.leading = leading
            table.setStyle(TableStyle([
                ("TOPPADDING", (0, 0), (-1, -1), padding),
                ("BOTTOMPADDING", (0, 0), (-1, -1), padding),
            ]))
            width, height = table.wrapOn(None, TABLE_RIGHT - TABLE_LEFT, available_height)
            if height <= available_height:
                break

    if height > available_height:
        raise ValueError(
            "The invoice/bill details are too long to fit in the available "
            "letterhead area. Please shorten the description and try again."
        )
    return table, width, height


def _select_letterhead(title):
    normalized_title = str(title or "").upper()
    if "BILL" in normalized_title or "RECEIPT" in normalized_title:
        return BILL_LETTERHEAD
    return INVOICE_LETTERHEAD


def generate_financial_pdf(title, project_name, requirement, amount,
                           reference, document_date, description):
    """Create an invoice/bill by overlaying a details table on the supplied PDF.

    The source letterhead PDF is used as the untouched background. Only the
    table is drawn over its blank central area; the logo, heading, signature,
    thank-you message and footer are not recreated or removed.
    """
    letterhead_path = _select_letterhead(title)
    if not letterhead_path.is_file():
        raise FileNotFoundError(
            f"Required company letterhead was not found: {letterhead_path}. "
            "Copy the supplied invoice and bill PDFs into projects/letterheads/."
        )

    # Clone the source PDF into a writer first. In pypdf 7+, pages must be
    # attached to a PdfWriter before merge_page() modifies their contents.
    writer = PdfWriter(clone_from=str(letterhead_path))
    if not writer.pages:
        raise ValueError(f"The letterhead PDF is empty: {letterhead_path}")

    background_page = writer.pages[0]
    page_width = float(background_page.mediabox.width)
    page_height = float(background_page.mediabox.height)

    overlay_buffer = BytesIO()
    overlay_canvas = canvas.Canvas(overlay_buffer, pagesize=(page_width, page_height))

    table, table_width, table_height = _build_details_table(
        project_name=project_name,
        requirement=requirement,
        amount=amount,
        reference=reference,
        document_date=document_date,
        description=description,
        available_height=TABLE_TOP - TABLE_BOTTOM,
    )

    table_x = (page_width - table_width) / 2
    table_y = TABLE_TOP - table_height
    table.drawOn(overlay_canvas, table_x, table_y)
    overlay_canvas.save()
    overlay_buffer.seek(0)

    overlay_reader = PdfReader(overlay_buffer)
    if not overlay_reader.pages:
        raise ValueError("The generated financial document overlay is empty.")
    overlay_page = overlay_reader.pages[0]
    background_page.merge_page(overlay_page)

    output_buffer = BytesIO()
    writer.write(output_buffer)
    output_buffer.seek(0)
    return ContentFile(output_buffer.getvalue())


def generate_requirement_invoice(requirement):
    content = generate_financial_pdf(
        title="ADDITIONAL REQUIREMENT INVOICE",
        project_name=requirement.project.project_name,
        requirement=requirement.title,
        amount=requirement.amount,
        reference=f"INV-AR-{requirement.pk}",
        document_date=requirement.created_at.date(),
        description=requirement.description,
    )

    requirement.invoice_file.save(
        f"invoice_AR_{requirement.pk}.pdf",
        content,
        save=False,
    )
    requirement.save(update_fields=["invoice_file"])


def generate_requirement_receipt(requirement, payment):
    content = generate_financial_pdf(
        title="PAYMENT BILL",
        project_name=requirement.project.project_name,
        requirement=requirement.title,
        amount=payment.amount,
        reference=payment.reference_number or f"PAY-{payment.pk}",
        document_date=payment.transaction_date,
        description=payment.description,
    )

    payment.receipt_file.save(
        f"receipt_{payment.pk}.pdf",
        content,
        save=False,
    )
    payment.save(update_fields=["receipt_file"])
