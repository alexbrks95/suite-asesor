"""Plotly figures for the Portfolio page. Presentation only: the data comes from asesor_core."""

from collections.abc import Sequence

import plotly.graph_objects as go

from asesor_core.portfolio.fees import FeeProjection
from asesor_core.portfolio.metrics import FundOverlap

ACCENT = "#3b7dd8"  # readable on light and dark themes
REFERENCE = "#8fa8c8"
MARGINS = {"l": 10, "r": 10, "t": 30, "b": 10}


def donut(
    labels: Sequence[str],
    values: Sequence[float],
    title: str,
    separators: str,
    percent_suffix: str,
) -> go.Figure:
    """Shares in % (0-100); slices under 3 % carry no label, to keep the ring readable."""
    figure = go.Figure(
        go.Pie(
            labels=list(labels),
            values=list(values),
            hole=0.45,
            sort=False,
            texttemplate=[f"%{{value:.1f}}{percent_suffix}" if v >= 3 else "" for v in values],
            hovertemplate=f"%{{label}}: %{{value:.1f}}{percent_suffix}<extra></extra>",
        )
    )
    figure.update_layout(
        title=title,
        margin=MARGINS,
        height=360,
        separators=separators,
        legend={"font": {"size": 11}},
    )
    return figure


def overlap_heatmap(
    overlaps: Sequence[FundOverlap],
    names: dict[str, str],
    title: str,
    separators: str,
    percent_suffix: str,
) -> go.Figure:
    """Symmetric matrix of pairwise overlaps (%), with the diagonal left blank."""
    isins = list(names)
    value = {(o.isin_a, o.isin_b): float(o.overlap_pct) for o in overlaps}
    value |= {(b, a): v for (a, b), v in value.items()}
    matrix = [[value.get((row, col)) for col in isins] for row in isins]
    labels = [names[isin] for isin in isins]
    decimal_mark = separators[0]
    text = [
        ["" if v is None else f"{v:.1f}".replace(".", decimal_mark) + percent_suffix for v in row]
        for row in matrix
    ]
    figure = go.Figure(
        go.Heatmap(
            z=matrix,
            x=labels,
            y=labels,
            colorscale="Blues",
            zmin=0,
            text=text,
            texttemplate="%{text}",
            hovertemplate=f"%{{y}} · %{{x}}: %{{z:.1f}}{percent_suffix}<extra></extra>",
            showscale=False,
        )
    )
    figure.update_layout(
        title=title, margin=MARGINS, height=120 + 70 * len(isins), separators=separators
    )
    figure.update_yaxes(autorange="reversed")
    return figure


def fee_lines(
    projection: FeeProjection,
    current_label: str,
    reference_label: str,
    x_title: str,
    y_title: str,
    separators: str,
) -> go.Figure:
    years = [year.year for year in projection.years]
    figure = go.Figure()
    figure.add_scatter(
        x=years,
        y=[float(year.value_reference) for year in projection.years],
        name=reference_label,
        line={"color": REFERENCE, "dash": "dash"},
    )
    figure.add_scatter(
        x=years,
        y=[float(year.value_current) for year in projection.years],
        name=current_label,
        line={"color": ACCENT, "width": 3},
    )
    figure.update_layout(
        margin=MARGINS,
        height=380,
        separators=separators,
        xaxis_title=x_title,
        yaxis_title=y_title,
        hovermode="x unified",
        legend={"orientation": "h", "y": -0.2},
    )
    figure.update_yaxes(tickformat=",.0f")
    return figure
