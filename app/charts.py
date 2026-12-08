"""Plotly figures for the app pages. Presentation only: the data comes from asesor_core."""

from collections.abc import Sequence

import plotly.graph_objects as go

from asesor_core.portfolio.fees import FeeProjection
from asesor_core.portfolio.history import PriceHistory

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


def correlation_heatmap(
    labels: Sequence[str],
    values: Sequence[Sequence[float | None]],
    separators: str,
) -> go.Figure:
    """Symmetric correlation matrix, from -1 (blue, the funds offset each other) to 1 (red,
    they move together)."""
    decimal_mark = separators[0]
    text = [
        ["" if v is None else f"{v:.2f}".replace(".", decimal_mark) for v in row] for row in values
    ]
    # Full names on the rows, numbers on the columns: long names on both axes squash the cells.
    numbers = [str(i) for i in range(1, len(labels) + 1)]
    names = [[(row, column) for column in labels] for row in labels]
    figure = go.Figure(
        go.Heatmap(
            z=[list(row) for row in values],
            x=numbers,
            y=[f"{number} · {label}" for number, label in zip(numbers, labels, strict=True)],
            colorscale="RdBu_r",
            zmin=-1,
            zmax=1,
            text=text,
            texttemplate="%{text}",
            customdata=names,
            hovertemplate="%{customdata[0]}<br>%{customdata[1]}: %{text}<extra></extra>",
            showscale=False,
            xgap=2,
            ygap=2,
        )
    )
    figure.update_layout(margin=MARGINS, height=80 + 60 * len(labels), separators=separators)
    figure.update_xaxes(side="top")
    figure.update_yaxes(autorange="reversed")
    return figure


def evolution_lines(
    series: Sequence[tuple[str, PriceHistory, bool]],
    y_title: str,
    separators: str,
) -> go.Figure:
    """Each history rebased to 100 at the first date they all share; (label, history,
    highlighted) per line, the highlighted ones (portfolio and benchmark) drawn thicker."""
    start = max(history.start for _, history, _ in series)
    figure = go.Figure()
    for label, history, highlighted in series:
        part = history.since(start)
        base = part.values[0]
        figure.add_scatter(
            x=list(part.dates),
            y=[100 * value / base for value in part.values],
            name=label,
            line={"width": 3} if highlighted else {"width": 1.2},
            opacity=1 if highlighted else 0.7,
        )
    figure.update_layout(
        margin=MARGINS,
        height=420,
        separators=separators,
        yaxis_title=y_title,
        hovermode="x unified",
        legend={"orientation": "h", "y": -0.15},
    )
    figure.update_yaxes(tickformat=",.0f")
    return figure


def fee_lines(
    projection: FeeProjection,
    with_label: str,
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
        y=[float(year.value_with_costs) for year in projection.years],
        name=with_label,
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


def scenario_lines(
    years: Sequence[int],
    lines: Sequence[tuple[str, Sequence[float], float]],
    x_title: str,
    y_title: str,
    final_label: str,
    separators: str,
) -> go.Figure:
    """One line per scenario, (label, value at the end of each year, value after the final
    redemption); the value after redemption is a marker on the last year."""
    figure = go.Figure()
    for (label, values, after), color in zip(lines, (ACCENT, REFERENCE), strict=False):
        figure.add_scatter(
            x=list(years), y=list(values), name=label, line={"color": color, "width": 3}
        )
        figure.add_scatter(
            x=[years[-1]],
            y=[after],
            name=f"{label} · {final_label}",
            mode="markers",
            marker={"color": color, "size": 11, "symbol": "diamond"},
        )
    figure.update_layout(
        margin=MARGINS,
        height=400,
        separators=separators,
        xaxis_title=x_title,
        yaxis_title=y_title,
        hovermode="x unified",
        legend={"orientation": "h", "y": -0.2},
    )
    figure.update_xaxes(dtick=1 if len(years) <= 20 else 5)
    figure.update_yaxes(tickformat=",.0f")
    return figure
