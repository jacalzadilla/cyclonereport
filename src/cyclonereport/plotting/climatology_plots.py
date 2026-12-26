"""Estacionalidad mensual, tendencia temporal, matriz radio-categoría y rosa de aproximación."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import numpy as np

from cyclonereport.plotting.style import (
    ACCENT_TEAL,
    NAVY,
    PLOT_I18N,
    SLATE,
    SS_COLORS,
    SS_ORDER,
    apply_editorial_style,
    localize_sector_label,
    wrap_plot_title,
)


def plot_seasonality_and_trend(
    payload: dict[str, Any],
    output_path: str | Path,
    *,
    language: str = "es",
) -> Path:
    """Figura 3: Panel doble con estacionalidad mensual y serie anual + tendencia."""
    apply_editorial_style()
    lang = language if language in PLOT_I18N else "es"
    t = PLOT_I18N[lang]

    meta = payload["metadata"]
    clim = payload["climatology"]
    seas = clim["seasonality"]
    ann = clim["annual_series"]
    rprim = float(clim["primary_radius_km"])

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.6, 4.3), gridspec_kw={"width_ratios": [1.0, 1.25]})

    # (a) Estacionalidad mensual apilada (TS / Cat 1-2 / Cat 3-5)
    months = np.arange(1, 13)
    m_all = np.array([int(seas["monthly_all"][str(m)]) for m in months], dtype=float)
    m_hurr = np.array([int(seas["monthly_hurricanes"][str(m)]) for m in months], dtype=float)
    m_maj = np.array([int(seas["monthly_major"][str(m)]) for m in months], dtype=float)

    m_ts = np.maximum(m_all - m_hurr, 0.0)
    m_c12 = np.maximum(m_hurr - m_maj, 0.0)

    ax1.bar(months, m_ts, color=SS_COLORS["TS"], edgecolor="white", linewidth=0.5, label=t["fig03_ts"])
    ax1.bar(months, m_c12, bottom=m_ts, color=SS_COLORS["Cat 2"], edgecolor="white", linewidth=0.5, label=t["fig03_cat12"])
    ax1.bar(months, m_maj, bottom=m_ts + m_c12, color=SS_COLORS["Cat 4"], edgecolor="white", linewidth=0.5, label=t["fig03_cat35"])
    ax1.set_xticks(months)
    ax1.set_xticklabels(t["months"], rotation=35, ha="right")
    ax1.set_ylabel(t["fig03_ylabel"])
    ax1.set_title(wrap_plot_title(t["fig03_a_title"].format(rprim=rprim), max_chars=44), fontsize=10.4, pad=8)
    ax1.set_ylim(0, max(5.0, float(m_all.max()) * 1.25))
    ax1.yaxis.set_major_locator(plt.MaxNLocator(integer=True))
    ax1.grid(axis="y")
    ax1.legend(loc="upper left", fontsize=7.6)

    # (b) Frecuencia anual + media móvil 5 años + anotación Kendall/Theil-Sen
    years = np.array(ann["years"], dtype=int)
    c_all = np.array(ann["counts_all"], dtype=float)
    c_hurr = np.array(ann["counts_hurricanes"], dtype=float)

    ax2.bar(years, c_all, color="#93B7D3", width=0.78, label=t["fig03_all_bar"])
    ax2.bar(years, c_hurr, color=NAVY, width=0.78, label=t["fig03_hurr_bar"])
    if len(years) >= 5:
        kernel = np.ones(5) / 5.0
        ma5 = np.convolve(c_all, kernel, mode="same")
        ax2.plot(years[2:-2], ma5[2:-2], color="#D62828", linewidth=1.8, label=t["fig03_ma5"])

    tr = ann["trend"]
    ax2.text(
        0.98,
        0.96,
        t["fig03_trend_txt"].format(
            tau=tr["kendall_tau"], p=tr["p_value"], slope=tr["slope_per_decade"]
        ),
        transform=ax2.transAxes,
        ha="right",
        va="top",
        fontsize=7.5,
        color=NAVY,
        bbox={"boxstyle": "round,pad=0.3", "facecolor": "#F5F8FB", "edgecolor": "#CBD5E1", "alpha": 0.94},
    )
    ax2.set_xlabel(t["fig03_xlabel_year"])
    ax2.set_ylabel(t["fig03_ylabel"])
    ax2.set_title(
        wrap_plot_title(t["fig03_b_title"].format(y0=meta["start_year"], y1=meta["end_year"]), max_chars=48),
        fontsize=10.4,
        pad=8,
    )
    max_ann = float(c_all.max()) if c_all.size else 1.0
    ax2.set_ylim(0, max(3.0, max_ann * 1.42))
    ax2.yaxis.set_major_locator(plt.MaxNLocator(integer=True))
    ax2.grid(axis="y")
    ax2.legend(loc="upper left", fontsize=7.5)

    fig.tight_layout(rect=[0, 0.045, 1, 1], w_pad=2.0)
    fig.text(0.99, 0.01, t["credit"], ha="right", va="bottom", fontsize=7.2, color=SLATE, style="italic")

    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(dest)
    plt.close(fig)
    return dest


def plot_approach_rose(
    payload: dict[str, Any],
    output_path: str | Path,
    *,
    language: str = "es",
) -> Path:
    """Figura 4: Rosa polar de dirección desde la cual se aproximan los ciclones (16 sectores)."""
    apply_editorial_style()
    lang = language if language in PLOT_I18N else "es"
    t = PLOT_I18N[lang]

    clim = payload["climatology"]
    rose = clim["approach_rose"]
    rprim = float(clim["primary_radius_km"])
    n_total = sum(int(r["count_all"]) for r in rose)
    dom_raw = clim.get("dominant_approach_sector") or "--"
    dom = localize_sector_label(dom_raw, lang)

    n_sec = len(rose)
    angles = np.linspace(0.0, 2.0 * np.pi, n_sec, endpoint=False)
    width = 2.0 * np.pi / n_sec * 0.85

    all_c = np.array([int(r["count_all"]) for r in rose], dtype=float)
    hurr_c = np.array([int(r["count_hurricanes"]) for r in rose], dtype=float)
    maj_c = np.array([int(r["count_major"]) for r in rose], dtype=float)

    ts_c = np.maximum(all_c - hurr_c, 0.0)
    c12_c = np.maximum(hurr_c - maj_c, 0.0)

    fig = plt.figure(figsize=(6.6, 6.5))
    ax = fig.add_subplot(1, 1, 1, projection="polar")
    ax.set_theta_zero_location("N")
    ax.set_theta_direction(-1)

    ax.bar(angles, ts_c, width=width, color=SS_COLORS["TS"], edgecolor="white", linewidth=0.6, label=t["fig03_ts"], alpha=0.9)
    ax.bar(angles, c12_c, width=width, bottom=ts_c, color=SS_COLORS["Cat 2"], edgecolor="white", linewidth=0.6, label=t["fig03_cat12"], alpha=0.92)
    ax.bar(angles, maj_c, width=width, bottom=ts_c + c12_c, color=SS_COLORS["Cat 4"], edgecolor="white", linewidth=0.6, label=t["fig03_cat35"], alpha=0.95)

    # Etiquetas de 8 rumbos principales localizados
    tick_angles = np.linspace(0.0, 2.0 * np.pi, 8, endpoint=False)
    raw_dirs = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
    ax.set_xticks(tick_angles)
    ax.set_xticklabels([localize_sector_label(d, lang) for d in raw_dirs], fontsize=9.5, fontweight="bold", color=NAVY)
    ax.tick_params(axis="x", pad=6)
    ax.yaxis.set_major_locator(plt.MaxNLocator(integer=True, nbins=5))
    r_max = float(all_c.max()) if all_c.size else 0.0
    if r_max > 0:
        ax.set_ylim(0.0, r_max * 1.12)
    ax.grid(True, linestyle="--", linewidth=0.6, color="#CBD5E1")

    fig.subplots_adjust(left=0.08, right=0.92, bottom=0.17, top=0.81)
    fig.suptitle(
        t["fig04_title"].format(rprim=rprim),
        x=0.5,
        y=0.96,
        ha="center",
        va="top",
        fontsize=11.0,
        fontweight="bold",
        color=NAVY,
    )
    fig.text(
        0.5,
        0.912,
        t["fig04_sub"].format(nprim=n_total, dom=dom),
        ha="center",
        va="top",
        fontsize=8.6,
        color=SLATE,
    )
    handles, labels = ax.get_legend_handles_labels()
    fig.legend(
        handles,
        labels,
        loc="lower center",
        bbox_to_anchor=(0.5, 0.048),
        ncol=3,
        fontsize=8.0,
    )
    fig.text(0.87, 0.01, t["credit"], ha="right", va="bottom", fontsize=7.2, color=SLATE, style="italic")

    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(dest)
    plt.close(fig)
    return dest


def plot_radii_category_matrix(
    payload: dict[str, Any],
    output_path: str | Path,
    *,
    language: str = "es",
) -> Path:
    """Figura 5: Conteo histórico por radio/categoría y curvas de probabilidad Poisson en vida útil."""
    apply_editorial_style()
    lang = language if language in PLOT_I18N else "es"
    t = PLOT_I18N[lang]

    meta = payload["metadata"]
    matrix = payload["climatology"]["radii_matrix"]
    radii_labels = [f"{r['radius_km']} km" for r in matrix]
    x = np.arange(len(matrix))

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.0, 4.6))

    # (a) Barras apiladas por categoría Saffir-Simpson en cada anillo
    bottom = np.zeros(len(matrix), dtype=float)
    cats_to_plot = [c for c in SS_ORDER if any(r["category_counts"].get(c, 0) > 0 for r in matrix)]
    for cat in cats_to_plot:
        vals = np.array([int(r["category_counts"].get(cat, 0)) for r in matrix], dtype=float)
        ax1.bar(x, vals, bottom=bottom, width=0.58, color=SS_COLORS[cat], edgecolor="white", linewidth=0.5, label=cat)
        bottom += vals

    max_bottom = float(bottom.max()) if bottom.size else 0.0
    for xi, tot in zip(x, bottom):
        ax1.text(xi, tot + max(0.5, 0.02 * max_bottom), f"{int(tot)}", ha="center", va="bottom", fontsize=8.5, fontweight="bold", color=NAVY)

    ax1.set_xticks(x)
    ax1.set_xticklabels(radii_labels)
    ax1.set_xlabel(t["fig05_xlabel_r"])
    ax1.set_ylabel(t["fig05_ylabel_n"].format(y0=meta["start_year"], y1=meta["end_year"]))
    ax1.set_title(wrap_plot_title(t["fig05_a_title"], max_chars=44), fontsize=10.2, pad=8)
    ax1.set_ylim(0, max(5.0, max_bottom * 1.20))
    ax1.grid(axis="y")
    ax1.legend(loc="upper left", ncol=2, fontsize=7.4)

    # (b) Curvas Poisson P(N >= 1) = 1 - exp(-lambda * L) para 50, 100 y 200 km
    L_grid = np.linspace(1.0, 100.0, 100)
    chosen_radii = [r for r in matrix if float(r["radius_km"]) in {50.0, 100.0, 200.0}] or matrix[:3]
    line_colors = [NAVY, ACCENT_TEAL, "#D97706"]

    for idx, row in enumerate(chosen_radii[:3]):
        col = line_colors[idx % len(line_colors)]
        r_val = row["radius_km"]
        lam_c1 = float(row["groups"]["hurricane_cat1_plus"]["rate_per_year"])
        lam_c3 = float(row["groups"]["major_cat3_plus"]["rate_per_year"])

        if lam_c1 > 0:
            p_c1 = 100.0 * (1.0 - np.exp(-lam_c1 * L_grid))
            ax2.plot(L_grid, p_c1, color=col, linewidth=1.9, linestyle="-", label=t["fig05_cat1_lbl"].format(r=r_val))
        if lam_c3 > 0:
            p_c3 = 100.0 * (1.0 - np.exp(-lam_c3 * L_grid))
            ax2.plot(L_grid, p_c3, color=col, linewidth=1.5, linestyle="--", label=t["fig05_cat3_lbl"].format(r=r_val))

    for L_ref in (25, 50, 100):
        ax2.axvline(L_ref, color="#CBD5E1", linestyle=":", linewidth=0.9)

    ax2.set_xlim(0, 102)
    ax2.set_ylim(0, 104)
    ax2.set_xlabel(t["fig05_xlabel_life"])
    ax2.set_ylabel(t["fig05_ylabel_prob"])
    ax2.set_title(wrap_plot_title(t["fig05_b_title"], max_chars=44), fontsize=10.2, pad=8)
    ax2.grid(True)
    ax2.legend(loc="lower right", fontsize=7.4, ncol=2)

    fig.tight_layout(rect=[0, 0.045, 1, 1], w_pad=2.2)
    fig.text(0.99, 0.01, t["credit"], ha="right", va="bottom", fontsize=7.2, color=SLATE, style="italic")

    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(dest)
    plt.close(fig)
    return dest