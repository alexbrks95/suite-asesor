"""Base PDF template shared by every report (fpdf2, pure Python).

A sober A4 layout: a header with the report title, section headings, paragraphs, bullet
lists, key-value blocks and tables, and a footer on every page with the disclaimer, a note
(versions and audit signature) and the page number. All text is passed in already
translated; this module only adds the few template texts it needs (disclaimer, page
number) from the locale catalogues.

The font is Lato (SIL Open Font License 1.1, see `fonts/OFL.txt`), embedded so that €, ñ
and accented letters render the same everywhere.
"""

from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from fpdf import FPDF, FontFace
from fpdf.enums import MethodReturnValue, TableCellFillMode, XPos, YPos

from asesor_core.common.i18n import Language, translate

FONTS_DIR = Path(__file__).parent / "fonts"
FONT_FAMILY = "Lato"

INK = (33, 37, 41)
ACCENT = (31, 58, 95)  # dark navy
MUTED = (108, 117, 125)
RULE = (206, 212, 218)
HEADER_FILL = (233, 237, 242)
STRIPE_FILL = (247, 248, 250)

NBSP = " "
UNITS_KEPT_WITH_FIGURE = ("€", "%")

MARGIN = 18  # mm
BODY_SIZE = 9.5
LINE_HEIGHT = 5


def format_datetime(moment: datetime, lang: Language) -> str:
    """Date and time in UTC, written the way each language expects."""
    moment = moment.astimezone(UTC)
    pattern = "%d/%m/%Y %H:%M UTC" if lang is Language.ES else "%Y-%m-%d %H:%M UTC"
    return moment.strftime(pattern)


def _escape_markdown(text: str) -> str:
    """Escape fpdf2's markdown markers so that data text is printed literally."""
    for marker in FPDF.MARKDOWN_MARKERS:
        text = text.replace(marker, FPDF.MARKDOWN_ESCAPE_CHARACTER + marker)
    return text


class ReportPDF(FPDF):
    """A4 report with a running header and footer."""

    def __init__(
        self,
        title: str,
        lang: Language,
        footer_note: str = "",
        generated_at: datetime | None = None,
    ) -> None:
        super().__init__(orientation="portrait", unit="mm", format="A4")
        self.report_title = title
        self.report_lang = lang  # not `lang`: FPDF.set_lang uses that name
        self.footer_note = footer_note
        self.set_margins(MARGIN, MARGIN + 4, MARGIN)
        self.set_auto_page_break(auto=True, margin=MARGIN + 6)
        self.add_font(FONT_FAMILY, "", FONTS_DIR / "Lato-Regular.ttf")
        self.add_font(FONT_FAMILY, "B", FONTS_DIR / "Lato-Bold.ttf")
        self.set_title(title)
        self.set_creator("Suite del Asesor")
        self.set_lang(lang.value)
        self.set_creation_date(generated_at or datetime.now(UTC))
        self.add_page()

    # --- Running header and footer ---------------------------------------------------------

    def header(self) -> None:
        self.set_font(FONT_FAMILY, "B", 8)
        self.set_text_color(*MUTED)
        self.set_y(MARGIN - 8)
        self.cell(0, 4, self.report_title.upper(), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_draw_color(*ACCENT)
        self.set_line_width(0.6)
        self.line(MARGIN, self.get_y() + 1, self.w - MARGIN, self.get_y() + 1)
        self.set_y(MARGIN + 4)
        self._reset_body()

    def footer(self) -> None:
        self.set_y(-(MARGIN + 2))
        self.set_draw_color(*RULE)
        self.set_line_width(0.2)
        self.line(MARGIN, self.get_y(), self.w - MARGIN, self.get_y())
        self.set_font(FONT_FAMILY, "", 7)
        self.set_text_color(*MUTED)
        page = translate("pdf.page", self.report_lang, page=self.page_no(), pages="{nb}")
        self.cell(
            0, 4, translate("disclaimer", self.report_lang), new_x=XPos.LMARGIN, new_y=YPos.TOP
        )
        self.cell(0, 4, page, align="R", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        if self.footer_note:
            self.cell(0, 4, self.footer_note, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    def normalize_text(self, text: str) -> str:
        """Keep a figure and its unit on the same line ("2.000 €", "25 %")."""
        for unit in UNITS_KEPT_WITH_FIGURE:
            text = text.replace(f" {unit}", f"{NBSP}{unit}")
        return super().normalize_text(text)

    # --- Content blocks ---------------------------------------------------------------------

    def _reset_body(self) -> None:
        self.set_font(FONT_FAMILY, "", BODY_SIZE)
        self.set_text_color(*INK)
        # Tables fill their unstriped rows with the current colour: keep it neutral.
        self.set_fill_color(255, 255, 255)

    def title_block(self, title: str, subtitle: str = "") -> None:
        self.set_font(FONT_FAMILY, "B", 18)
        self.set_text_color(*ACCENT)
        self.multi_cell(0, 9, title, align="L", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        if subtitle:
            self.set_font(FONT_FAMILY, "", 10)
            self.set_text_color(*MUTED)
            self.multi_cell(0, 5, subtitle, align="L", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.ln(3)
        self._reset_body()

    def ensure_space(self, height: float) -> None:
        """Start a new page if less than `height` mm are left above the footer."""
        if self.get_y() + height > self.page_break_trigger:
            self.add_page()

    def heading(self, text: str, keep: float = 40) -> None:
        """A section heading; starts a new page if less than `keep` mm are left below it, so
        that a heading is not left alone at the bottom of a page (pass more for a heading
        followed by a help text and a table)."""
        self.ensure_space(keep)
        self.ln(4)
        self.set_font(FONT_FAMILY, "B", 12)
        self.set_text_color(*ACCENT)
        self.cell(0, 7, text, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_draw_color(*RULE)
        self.set_line_width(0.2)
        self.line(MARGIN, self.get_y(), self.w - MARGIN, self.get_y())
        self.ln(2)
        self._reset_body()

    def subheading(self, text: str, keep: float = 30) -> None:
        """A sub-heading; starts a new page rather than stay alone at the bottom of one (less
        than `keep` mm left below it)."""
        self.ensure_space(keep)
        self.ln(1)
        self.set_font(FONT_FAMILY, "B", 10)
        self.set_text_color(*INK)
        self.multi_cell(0, 5.5, text, align="L", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self._reset_body()

    def paragraph(self, text: str, muted: bool = False, bold: bool = False) -> None:
        self.set_text_color(*(MUTED if muted else INK))
        self.set_font(FONT_FAMILY, "B" if bold else "", BODY_SIZE)
        self.multi_cell(0, LINE_HEIGHT, text, align="L", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.ln(1)
        self._reset_body()

    def bullets(self, items: Sequence[tuple[str, str]]) -> None:
        """Bullet list of (label, text); the label, such as a rule id, is printed in bold.

        Wrapped lines are aligned with the start of the text (hanging indent).
        """
        bullet_x, text_x = MARGIN + 3, MARGIN + 7
        for label, text in items:
            body = _escape_markdown(text)
            if label:
                body = f"**{_escape_markdown(label)}** · {body}"
            # Keep each item whole: never split one bullet across two pages.
            height = self.multi_cell(
                self.w - MARGIN - text_x, LINE_HEIGHT, body, markdown=True,
                dry_run=True, output=MethodReturnValue.HEIGHT,
            )  # fmt: skip
            self.ensure_space(float(height))  # pyright: ignore[reportArgumentType]
            self.set_x(bullet_x)
            self.cell(text_x - bullet_x, LINE_HEIGHT, "•")
            self.set_left_margin(text_x)
            self.multi_cell(
                0, LINE_HEIGHT, body, align="L", markdown=True,
                new_x=XPos.LMARGIN, new_y=YPos.NEXT,
            )  # fmt: skip
            self.set_left_margin(MARGIN)
        self.set_x(MARGIN)
        self.ln(1)

    def key_values(self, rows: Sequence[tuple[str, str]], key_width: float = 55) -> None:
        for key, value in rows:
            self.set_font(FONT_FAMILY, "B", BODY_SIZE)
            self.cell(key_width, LINE_HEIGHT, key)
            self.set_font(FONT_FAMILY, "", BODY_SIZE)
            self.multi_cell(0, LINE_HEIGHT, value, align="L", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.ln(1)

    def notice(self, text: str) -> None:
        """A highlighted paragraph (status, warnings)."""
        self.set_fill_color(*HEADER_FILL)
        self.set_font(FONT_FAMILY, "B", BODY_SIZE)
        self.multi_cell(
            0, LINE_HEIGHT + 1, text, align="L", fill=True, padding=2,
            new_x=XPos.LMARGIN, new_y=YPos.NEXT,
        )  # fmt: skip
        self.ln(2)
        self._reset_body()

    def data_table(
        self,
        headings: Sequence[str],
        rows: Sequence[Sequence[str]],
        col_widths: Sequence[float] | None = None,
    ) -> None:
        """A table with a shaded heading row and striped body rows; long cells wrap."""
        self.set_font(FONT_FAMILY, "", BODY_SIZE - 0.5)
        self.set_draw_color(*RULE)
        self.set_line_width(0.2)
        with self.table(
            col_widths=tuple(col_widths) if col_widths else None,
            text_align="LEFT",
            line_height=LINE_HEIGHT,
            padding=1.2,
            headings_style=FontFace(emphasis="BOLD", color=INK, fill_color=HEADER_FILL),
            cell_fill_color=STRIPE_FILL,
            cell_fill_mode=TableCellFillMode.ROWS,
            borders_layout="HORIZONTAL_LINES",
        ) as table:
            heading_row = table.row()
            for heading in headings:
                heading_row.cell(heading)
            for values in rows:
                row = table.row()
                for value in values:
                    row.cell(value)
        self.ln(2)
        self._reset_body()

    def bar_rows(self, rows: Sequence[tuple[str, float, str]], label_width: float = 62) -> None:
        """Horizontal bars: (label, share of the longest bar 0-1, value text) per row."""
        value_width = 22
        bar_space = self.w - 2 * MARGIN - label_width - value_width - 2
        self.set_font(FONT_FAMILY, "", BODY_SIZE - 0.5)
        for label, share, value in rows:
            if self.get_y() > self.h - MARGIN - 12:
                self.add_page()
            y = self.get_y()
            self.set_x(MARGIN)
            self.cell(label_width, LINE_HEIGHT, label)
            self.set_fill_color(*ACCENT)
            width = max(0.0, min(1.0, share)) * bar_space
            if width > 0:
                self.rect(MARGIN + label_width, y + 1, width, LINE_HEIGHT - 2, style="F")
            self.set_xy(MARGIN + label_width + bar_space + 2, y)
            self.cell(value_width, LINE_HEIGHT, value, align="R")
            self.set_xy(MARGIN, y + LINE_HEIGHT + 0.6)
        self.ln(2)
        self._reset_body()

    def render(self) -> bytes:
        return bytes(self.output())
