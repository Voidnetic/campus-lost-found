"""PDF handover slip, made with ReportLab."""
from io import BytesIO

from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def handover_slip(log):
    claim = log.claim
    item = claim.item
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, topMargin=2 * cm, bottomMargin=2 * cm,
                            title=f"Handover slip HO-{log.pk:05d}")
    styles = getSampleStyleSheet()
    local = timezone.localtime(log.handed_over_at)

    rows = [
        ["Slip number", f"HO-{log.pk:05d}"],
        ["Item", item.title],
        ["Category", item.category.name],
        ["Found at", str(item.location)],
        ["Date found", item.date_occurred.strftime("%d %b %Y")],
        ["Found by", str(item.reported_by)],
        ["Claim number", f"CL-{claim.pk:05d}"],
        ["Claimant account", f"{claim.claimant} ({claim.claimant.university_id or 'no ID on file'})"],
        ["Received by", log.received_by_name],
        ["ID card checked", log.id_checked],
        ["Handed over by", str(log.handed_over_by)],
        ["Date and time", local.strftime("%d %b %Y, %I:%M %p")],
        ["Notes", log.notes or "-"],
    ]
    table = Table(rows, colWidths=[5 * cm, 11 * cm])
    table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#eef2f7")),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#9aa5b1")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("PADDING", (0, 0), (-1, -1), 6),
    ]))

    story = [
        Paragraph("Campus Lost &amp; Found Portal", styles["Title"]),
        Paragraph("Item Handover Slip", styles["Heading2"]),
        Spacer(1, 0.4 * cm),
        table,
        Spacer(1, 1.5 * cm),
        Table([["______________________", "______________________"],
               ["Receiver signature", "Helpdesk signature"]],
              colWidths=[8 * cm, 8 * cm]),
        Spacer(1, 1 * cm),
        Paragraph(f"Generated {timezone.localtime().strftime('%d %b %Y %I:%M %p')}. "
                  "Keep this slip as proof of collection.", styles["Italic"]),
    ]
    doc.build(story)
    return buffer.getvalue()
