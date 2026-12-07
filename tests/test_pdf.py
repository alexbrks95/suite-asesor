"""Tests for the base PDF template."""

from datetime import UTC, datetime
from io import BytesIO

import pytest
from pypdf import PdfReader

from asesor_core.common.i18n import Language, translate
from asesor_core.common.pdf import NBSP, ReportPDF, _escape_markdown, format_datetime

MOMENT = datetime(2026, 12, 7, 15, 30, tzinfo=UTC)


def text_of(data: bytes) -> str:
    return "\n".join(page.extract_text() for page in PdfReader(BytesIO(data)).pages)


def sample_pdf(lang: Language, rows: int = 3) -> bytes:
    pdf = ReportPDF("Informe de pruebas", lang, footer_note="Nota v1", generated_at=MOMENT)
    pdf.title_block("Título con tildes: acción, cañón, pingüino", "Subtítulo")
    pdf.heading("Sección")
    pdf.subheading("Apartado")
    pdf.paragraph("Importe: 1.234,56 € — año fiscal")
    pdf.paragraph("Texto secundario", muted=True)
    pdf.paragraph("Texto en negrita", bold=True)
    pdf.bullets([("R-01", "Motivo con **asteriscos** y __guiones__"), ("", "Sin etiqueta")])
    pdf.key_values([("Clave", "Valor")])
    pdf.notice("Aviso destacado")
    pdf.data_table(
        ["Columna A", "Columna B"],
        [(f"Fila {n}", "España") for n in range(rows)],
        col_widths=(100, 74),
    )
    return pdf.render()


def test_renders_a_pdf_with_metadata():
    data = sample_pdf(Language.ES)
    assert data.startswith(b"%PDF")
    reader = PdfReader(BytesIO(data))
    assert reader.metadata is not None
    assert reader.metadata.title == "Informe de pruebas"


def test_special_characters_survive():
    text = text_of(sample_pdf(Language.ES))
    for fragment in ("€", "ñ", "acción", "pingüino", "España", "1.234,56"):
        assert fragment in text


def test_markdown_markers_in_data_are_printed_literally():
    text = text_of(sample_pdf(Language.ES))
    assert "**asteriscos**" in text
    assert "__guiones__" in text


@pytest.mark.parametrize("lang", list(Language))
def test_footer_has_disclaimer_note_and_page_numbers(lang: Language):
    data = sample_pdf(lang, rows=120)
    reader = PdfReader(BytesIO(data))
    pages = len(reader.pages)
    assert pages > 1
    last = reader.pages[-1].extract_text()
    # The disclaimer may wrap, so compare without line breaks.
    flat = " ".join(last.split())
    assert translate("disclaimer", lang) in flat
    assert "Nota v1" in flat
    assert translate("pdf.page", lang, page=pages, pages=pages) in flat


def test_units_stay_with_their_figure():
    pdf = ReportPDF("T", Language.ES)
    assert pdf.normalize_text("perder 2.000 € o un 25 %") == "perder 2.000 € o un 25 %"
    # A narrow cell forces a wrap: the euro sign never starts a line on its own.
    pdf.data_table(["A"], [("ganar hasta 2.500 € o perder hasta 2.000 €",)], col_widths=(40,))
    lines = [line.strip() for line in text_of(pdf.render()).splitlines()]
    assert "€" not in lines


def test_format_datetime_by_language():
    assert format_datetime(MOMENT, Language.ES) == "07/12/2026 15:30 UTC"
    assert format_datetime(MOMENT, Language.EN) == "2026-12-07 15:30 UTC"


def test_escape_markdown_escapes_every_marker():
    assert _escape_markdown("a**b__c~~d--e") == "a\\**b\\__c\\~~d\\--e"


def test_bar_rows_print_labels_and_values():
    pdf = ReportPDF("T", Language.ES)
    pdf.bar_rows([("Europa", 1.0, "49,1 %"), ("Japón", 0.06, "2,9 %"), ("Vacía", 0.0, "0,0 %")])
    text = text_of(pdf.render()).replace(NBSP, " ")
    for fragment in ("Europa", "49,1 %", "Japón", "2,9 %", "Vacía"):
        assert fragment in text


def test_bar_rows_clamp_shares_and_break_pages():
    pdf = ReportPDF("T", Language.ES)
    pdf.bar_rows([(f"Fila {n}", 1.5 if n % 2 else -1.0, f"{n} %") for n in range(80)])
    reader = PdfReader(BytesIO(pdf.render()))
    assert len(reader.pages) > 1
    assert "Fila 79" in reader.pages[-1].extract_text()


def _fill_until(pdf: ReportPDF, free_mm: float) -> None:
    """Add short paragraphs until about `free_mm` mm are left above the footer."""
    while pdf.page_break_trigger - pdf.get_y() > free_mm:
        pdf.paragraph("Relleno")


def test_heading_keeps_the_space_it_is_asked_for():
    pdf = ReportPDF("T", Language.ES)
    _fill_until(pdf, 50)
    pdf.heading("Cabe con lo de siempre")
    assert pdf.page_no() == 1
    _fill_until(pdf, 50)
    pdf.heading("Necesita más", keep=70)
    assert pdf.page_no() == 2


def test_a_bullet_is_never_split_across_pages():
    pdf = ReportPDF("T", Language.ES)
    _fill_until(pdf, 8)
    long_text = "Un motivo largo que ocupa varias líneas en la página. " * 6
    pdf.bullets([("R-01", long_text)])
    reader = PdfReader(BytesIO(pdf.render()))
    assert len(reader.pages) == 2
    assert "R-01" in reader.pages[1].extract_text()
    assert "Relleno" not in reader.pages[1].extract_text()
