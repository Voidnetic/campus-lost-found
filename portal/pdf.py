"""PDF documents made with ReportLab.

PdfDocument draws the parts every document shares (title, subtitle, footer);
each subclass only supplies its own content. HandoverSlip is the slip the
helpdesk prints when an item is returned.

OOP: ABSTRACTION + TEMPLATE METHOD (render() is fixed, body() is abstract),
INHERITANCE (HandoverSlip extends PdfDocument), ENCAPSULATION (the slip
reads the handover log through its own private fields).
"""
from abc import ABC, abstractmethod
from io import BytesIO

from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


class PdfDocument(ABC):
    """Base class for every PDF the portal produces."""

    heading = "AirFind: Campus Lost &amp; Found"
    subtitle = ""
    footer_note = ""
    label_colour = colors.HexColor("#eef2f7")
    grid_colour = colors.HexColor("#9aa5b1")

    def __init__(self):
        self.styles = getSampleStyleSheet()

    @property
    @abstractmethod
    def document_title(self):
        """Shown in the PDF viewer's title bar."""

    @abstractmethod
    def body(self):
        """The flowables (tables, paragraphs) specific to this document."""

    def key_value_table(self, rows, widths=(5 * cm, 11 * cm)):
        """A two-column label/value table, used by any subclass that needs one."""
        table = Table(rows, colWidths=list(widths))
        table.setStyle(TableStyle([
            ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
            ("BACKGROUND", (0, 0), (0, -1), self.label_colour),
            ("GRID", (0, 0), (-1, -1), 0.5, self.grid_colour),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("PADDING", (0, 0), (-1, -1), 6),
        ]))
        return table

    def render(self):
        """Build the whole PDF and return its bytes. Subclasses don't override this."""
        buffer = BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=A4, topMargin=2 * cm, bottomMargin=2 * cm,
                                title=self.document_title)
        story = [Paragraph(self.heading, self.styles["Title"])]
        if self.subtitle:
            story.append(Paragraph(self.subtitle, self.styles["Heading2"]))
        story.append(Spacer(1, 0.4 * cm))
        story.extend(self.body())
        story.append(Spacer(1, 1 * cm))
        generated = timezone.localtime().strftime("%d %b %Y %I:%M %p")
        story.append(Paragraph(f"Generated {generated}. {self.footer_note}", self.styles["Italic"]))
        doc.build(story)
        return buffer.getvalue()


class HandoverSlip(PdfDocument):
    """Printed when the helpdesk hands an item back to its owner."""

    subtitle = "Item Handover Slip"
    footer_note = "Keep this slip as proof of collection."

    def __init__(self, log):
        super().__init__()
        self._log = log
        self._claim = log.claim
        self._item = log.claim.item

    @property
    def number(self):
        return f"HO-{self._log.pk:05d}"

    @property
    def document_title(self):
        return f"Handover slip {self.number}"

    def rows(self):
        log, claim, item = self._log, self._claim, self._item
        return [
            ["Slip number", self.number],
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
            ["Date and time", timezone.localtime(log.handed_over_at).strftime("%d %b %Y, %I:%M %p")],
            ["Notes", log.notes or "-"],
        ]

    def body(self):
        signatures = Table([["______________________", "______________________"],
                            ["Receiver signature", "Helpdesk signature"]],
                           colWidths=[8 * cm, 8 * cm])
        return [self.key_value_table(self.rows()), Spacer(1, 1.5 * cm), signatures]


def handover_slip(log):
    """Shortcut: the PDF bytes for one handover."""
    return HandoverSlip(log).render()
