"""Perfiles radiales de viento Holland (Top 3), serie de CPA y curva de periodos de retorno en sitio."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import numpy as np

from cyclonereport.plotting.style import (
    DANGEROUS_COLOR,
    NAVIGABLE_COLOR,
    NAVY,
    PLOT_I18N,
    SLATE,
    TOP5_COLORS,
    apply_editorial_style,
    wrap_plot_title,
)


def _place_non_overlapping_labels(
    ax: Any,
    items: list[tuple[float, float, str]],
    all_points: list[tuple[float, float]],
    *,
    x_max: float,
    y_max: float,
    ref_lines_y: tuple[float, ...] = (29.0, 43.5),
) -> None:
    """Coloca etiquetas de puntos Top 5 evitando solapamientos entre textos, puntos, líneas y leyenda."""
    placed_boxes: list[tuple[float, float, float, float]] = []
    # Zona reservada de la leyenda en la esquina superior derecha (en coordenadas normalizadas)
    legend_box = (0.62, 0.80, 0.99, 0.99)
    norm_all_pts = [(px / x_max, py / y_max) for px, py in all_points]
    norm_refs = [ry / y_max for ry in ref_lines_y]

    # Candidatos: (dx_pt, dy_pt, ha, va)
    candidates: list[tuple[float, float, str, str]] = [
        (7, 4, "left", "bottom"),
        (7, -5, "left", "top"),
        (8, 0, "left", "center"),
        (-7, 4, "right", "bottom"),
        (-7, -5, "right", "top"),
        (8, 13, "left", "bottom"),
        (8, -14, "left", "top"),
        (-8, 13, "right", "bottom"),
        (-8, -14, "right", "top"),
        (18, 10, "left", "bottom"),
        (18, -12, "left", "top"),
        (0, 14, "center", "bottom"),
        (0, -15, "center", "top"),
    ]

    # Conversión aproximada de puntos a fracción de ejes para un panel ~5.0 x 3.6 in
    pt_to_nx = 1.0 / 360.0
    pt_to_ny = 1.0 / 260.0

    def _overlap_area(a: tuple[float, float, float, float], b: tuple[float, float, float, float], pad: float = 0.0) -> float:
        ox = max(0.0, min(a[2] + pad, b[2] + pad) - max(a[0] - pad, b[0] - pad))
        oy = max(0.0, min(a[3] + pad, b[3] + pad) - max(a[1] - pad, b[1] - pad))
        return ox * oy

    for x_val, y_val, text in sorted(items, key=lambda item: item[1], reverse=True):
        nx = x_val / x_max
        ny = y_val / y_max
        w = len(text) * 0.0155 + 0.025
        h = 0.052

        best_score = float("inf")
        best_cand = candidates[0]
        best_box = (nx, ny, nx + w, ny + h)

        for dx, dy, ha, va in candidates:
            cx = nx + dx * pt_to_nx
            cy = ny + dy * pt_to_ny
            if ha == "left":
                x0, x1 = cx, cx + w
            elif ha == "right":
                x0, x1 = cx - w, cx
            else:
                x0, x1 = cx - w / 2.0, cx + w / 2.0

            if va == "bottom":
                y0, y1 = cy, cy + h
            elif va == "top":
                y0, y1 = cy - h, cy
            else:
                y0, y1 = cy - h / 2.0, cy + h / 2.0

            box = (x0, y0, x1, y1)
            score = 0.0

            # Penalizar salida de los límites del gráfico
            if x0 < 0.02:
                score += (0.02 - x0) * 80.0
            if x1 > 0.98:
                score += (x1 - 0.98) * 80.0
            if y0 < 0.03:
                score += (0.03 - y0) * 80.0
            if y1 > 0.97:
                score += (y1 - 0.97) * 80.0

            # Penalizar solapamiento con la leyenda
            score += _overlap_area(box, legend_box, pad=0.01) * 500.0

            # Penalizar solapamiento con etiquetas ya colocadas
            for pb in placed_boxes:
                score += _overlap_area(box, pb, pad=0.012) * 800.0

            # Penalizar cobertura de puntos dispersos cercanos
            for px, py in norm_all_pts:
                if abs(px - nx) < 1e-6 and abs(py - ny) < 1e-6:
                    continue
                if (x0 - 0.012) <= px <= (x1 + 0.012) and (y0 - 0.015) <= py <= (y1 + 0.015):
                    score += 6.0

            # Penalizar cruce directo con líneas de referencia horizontales
            for ry in norm_refs:
                if (y0 - 0.005) <= ry <= (y1 + 0.005):
                    score += 2.5

            # Preferir desplazamientos cortos cuando no hay colisión
            score += (abs(dx) + abs(dy)) * 0.015

            if score < best_score:
                best_score = score
                best_cand = (dx, dy, ha, va)
                best_box = box

        placed_boxes.append(best_box)
        dx, dy, ha, va = best_cand
        use_arrow = (dx * dx + dy * dy) >= 144.0
        ax.annotate(
            text,
            xy=(x_val, y_val),
            xytext=(dx, dy),
            textcoords="offset points",
            ha=ha,
            va=va,
            fontsize=7.3,
            fontweight="bold",
            color=NAVY,
            bbox={"boxstyle": "round,pad=0.14", "facecolor": "white", "edgecolor": "none", "alpha": 0.82},
            arrowprops={"arrowstyle": "-", "color": "#94A3B8", "lw": 0.65, "shrinkA": 0, "shrinkB": 3} if use_arrow else None,
            zorder=7,
        )


def plot_radial_profiles(
    payload: dict[str, Any],
    output_path: str | Path,
    *,
    language: str = "es",
) -> Path:
    """Figura 6: Perfiles radiales Holland U10(r) en lado peligroso y navegable para el Top 3."""
    apply_editorial_style()
    lang = language if language in PLOT_I18N else "es"
    t = PLOT_I18N[lang]

    profiles = (payload.get("parametric") or {}).get("top_radial_profiles", [])[:3]
    n_p = max(1, len(profiles))

    fig, axes = plt.subplots(1, n_p, figsize=(3.7 * n_p + 0.8, 4.2), sharey=True)
    if n_p == 1:
        axes = [axes]

    u_max = 0.0
    for idx, ax in enumerate(axes):
        if idx >= len(profiles):
            ax.axis("off")
            continue
        prof = profiles[idx]
        r = np.array(prof["r_km"], dtype=float)
        u_d = np.array(prof["u10_dangerous_ms"], dtype=float)
        u_n = np.array(prof["u10_navigable_ms"], dtype=float)
        col = TOP5_COLORS[idx % len(TOP5_COLORS)]
        if u_d.size:
            u_max = max(u_max, float(np.nanmax(u_d)))

        ax.plot(r, u_d, color=col, linewidth=2.0, linestyle="-", label=t["fig06_dang"])
        ax.plot(r, u_n, color=col, linewidth=1.4, linestyle="--", alpha=0.75, label=t["fig06_navi"])
        ax.fill_between(r, u_n, u_d, color=col, alpha=0.10)

        rmw = float(prof["rmw_km"])
        ax.axvline(rmw, color=SLATE, linestyle=":", linewidth=1.1, label=t["fig06_rmw"].format(rmw=rmw))

        r_site = float(prof["dist_at_peak_km"])
        u_site = float(prof["site_u10_ms"])
        u_max = max(u_max, u_site)
        ax.scatter(
            [r_site],
            [u_site],
            marker="*",
            s=150,
            facecolor="#FACC15",
            edgecolor=NAVY,
            linewidth=1.0,
            zorder=6,
            label=t["fig06_site_pt"].format(r=r_site, u=u_site),
        )

        ax.set_title(f"#{idx+1} {prof['label']}", fontsize=10.0, pad=8)
        ax.set_xlabel(t["fig06_xlabel"], fontsize=8.3)
        ax.set_xlim(0, 220)
        ax.grid(True)
        ax.legend(loc="upper right", fontsize=7.0, framealpha=0.92)

    if u_max > 0:
        axes[0].set_ylim(0.0, u_max * 1.18)
    axes[0].set_ylabel(t["fig06_ylabel"], fontsize=9.0)
    fig.suptitle(t["fig06_title"], fontsize=11.0, fontweight="bold", color=NAVY, y=0.985)
    fig.tight_layout(rect=[0, 0.045, 1, 0.93], w_pad=1.8)
    fig.text(0.99, 0.01, t["credit"], ha="right", va="bottom", fontsize=7.2, color=SLATE, style="italic")

    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(dest)
    plt.close(fig)
    return dest


def plot_site_recurrence_and_cpa(
    payload: dict[str, Any],
    output_path: str | Path,
    *,
    language: str = "es",
) -> Path:
    """Figura 7: Curva de periodos de retorno U10 (POT-GPD) y dispersión U10 vs. CPA."""
    apply_editorial_style()
    lang = language if language in PLOT_I18N else "es"
    t = PLOT_I18N[lang]

    rec = (payload.get("recurrence") or {}).get("wind_u10") or {}
    impacts = (payload.get("parametric") or {}).get("all_site_impacts", [])
    top5_sids = {s["sid"] for s in payload.get("top_storms", [])[:5]}

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.4, 4.7))

    # (a) Curva de retorno POT-GPD
    emp = rec.get("empirical_points", [])
    if emp:
        emp_tr = np.array([p["return_period"] for p in emp], dtype=float)
        emp_val = np.array([p["value"] for p in emp], dtype=float)
        ax1.scatter(emp_tr, emp_val, s=26, color=NAVY, alpha=0.85, zorder=5, label=t["fig07_emp"])

    if rec.get("status") == "fitted":
        u = float(rec["threshold"])
        xi = float(rec["shape"])
        sigma = float(rec["scale"])
        lam = float(rec["rate_per_year"])
        rls = rec.get("return_levels", {})
        tr_keys = sorted(rls.keys(), key=lambda k: float(k))
        tr_pts = np.array([float(rls[k]["return_period"]) for k in tr_keys], dtype=float)
        val_pts = np.array([rls[k]["value"] for k in tr_keys], dtype=float)
        ci_lo = np.array([rls[k]["ci_low"] if rls[k]["ci_low"] is not None else np.nan for k in tr_keys], dtype=float)
        ci_hi = np.array([rls[k]["ci_high"] if rls[k]["ci_high"] is not None else np.nan for k in tr_keys], dtype=float)

        tr_min_curve = max(1.05 / max(lam, 1e-4), 1.5)
        tr_grid = np.geomspace(tr_min_curve, max(float(tr_pts.max()), 200.0) * 1.1, 150)
        m = lam * tr_grid
        if abs(xi) < 1e-6:
            y_curve = u + sigma * np.log(m)
        else:
            y_curve = u + (sigma / xi) * (np.power(m, xi) - 1.0)

        ax1.plot(
            tr_grid,
            y_curve,
            color="#D62828",
            linewidth=2.0,
            zorder=4,
            label=t["fig07_fit"].format(est=rec.get("estimator_used", "MLE"), xi=xi),
        )
        valid_ci = np.isfinite(ci_lo) & np.isfinite(ci_hi)
        if np.sum(valid_ci) >= 2:
            ax1.fill_between(
                tr_pts[valid_ci],
                ci_lo[valid_ci],
                ci_hi[valid_ci],
                color="#D62828",
                alpha=0.16,
                zorder=2,
                label=t["fig07_ci"],
            )
            ax1.plot(tr_pts[valid_ci], ci_lo[valid_ci], color="#D62828", linestyle="--", linewidth=0.9, alpha=0.7)
            ax1.plot(tr_pts[valid_ci], ci_hi[valid_ci], color="#D62828", linestyle="--", linewidth=0.9, alpha=0.7)

        # Anotar Tr=50 (abajo-derecha) y Tr=100 (arriba-izquierda) para no cruzar la curva creciente
        for k_ann in ("50", "100"):
            if k_ann in rls and rls[k_ann]["value"] is not None:
                v_a = float(rls[k_ann]["value"])
                ax1.scatter([float(k_ann)], [v_a], color="#D62828", s=34, zorder=6)
                is_t50 = k_ann == "50"
                ax1.annotate(
                    f"T{k_ann}: {v_a:.1f}",
                    xy=(float(k_ann), v_a),
                    xytext=(8, -11) if is_t50 else (-8, 10),
                    textcoords="offset points",
                    ha="left" if is_t50 else "right",
                    va="top" if is_t50 else "bottom",
                    fontsize=7.6,
                    fontweight="bold",
                    color="#991B1B",
                    bbox={"boxstyle": "round,pad=0.14", "facecolor": "white", "edgecolor": "none", "alpha": 0.80},
                    zorder=7,
                )
    else:
        ax1.text(
            0.5,
            0.5,
            t["fig07_insuff"],
            transform=ax1.transAxes,
            ha="center",
            va="center",
            fontsize=8.5,
            color=SLATE,
            bbox={"boxstyle": "round,pad=0.4", "facecolor": "#F5F8FB", "edgecolor": "#CBD5E1"},
        )

    # Líneas de referencia equivalentes U10 (10-min) para Cat 1 (64 kt * 0.5144 * 0.88 ≈ 29.0) y Cat 3 (≈ 43.5)
    ax1.axhline(29.0, color="#D97706", linestyle=":", linewidth=1.0, alpha=0.85, label=t["fig07_cat1_ref"])
    ax1.axhline(43.5, color="#7B2CBF", linestyle=":", linewidth=1.0, alpha=0.85, label=t["fig07_cat3_ref"])

    ax1.set_xscale("log")
    ax1.set_xlabel(t["fig07_tr_xlabel"])
    ax1.set_ylabel(t["fig07_u10_ylabel"])
    ax1.set_title(wrap_plot_title(t["fig07_a_title"], max_chars=44), fontsize=10.2, pad=8)
    ax1.grid(True, which="both", alpha=0.65)
    ax1.legend(loc="upper left", fontsize=7.2, framealpha=0.92)

    # (b) Dispersión U10 reconstruido vs CPA (lado peligroso vs navegable)
    dang = [x for x in impacts if x.get("side") == "dangerous"]
    navi = [x for x in impacts if x.get("side") != "dangerous"]

    if dang:
        ax2.scatter(
            [x["cpa_dist_km"] for x in dang],
            [x["site_wind_10min_ms"] for x in dang],
            s=30,
            color=DANGEROUS_COLOR,
            alpha=0.8,
            edgecolor="white",
            linewidth=0.4,
            label=t["dangerous"],
            zorder=4,
        )
    if navi:
        ax2.scatter(
            [x["cpa_dist_km"] for x in navi],
            [x["site_wind_10min_ms"] for x in navi],
            s=28,
            color=NAVIGABLE_COLOR,
            alpha=0.72,
            edgecolor="white",
            linewidth=0.4,
            label=t["navigable"],
            zorder=3,
        )

    ax2.axhline(29.0, color="#D97706", linestyle=":", linewidth=0.9, alpha=0.8)
    ax2.axhline(43.5, color="#7B2CBF", linestyle=":", linewidth=0.9, alpha=0.8)
    ax2.set_xlabel(t["fig07_cpa_xlabel"])
    ax2.set_ylabel(t["fig07_u10_ylabel"])
    ax2.set_title(wrap_plot_title(t["fig07_b_title"], max_chars=44), fontsize=10.2, pad=8)

    max_cpa = max((float(x["cpa_dist_km"]) for x in impacts), default=200.0)
    max_u10 = max((float(x["site_wind_10min_ms"]) for x in impacts), default=45.0)
    x_lim_hi = max(50.0, max_cpa * 1.08)
    y_lim_hi = max(50.0, max_u10, 43.5) * 1.15
    ax2.set_xlim(0.0, x_lim_hi)
    ax2.set_ylim(0.0, y_lim_hi)
    ax2.grid(True)
    ax2.legend(loc="upper right", fontsize=7.6, framealpha=0.92)

    # Etiquetar Top 5 evitando solapamientos con otros textos, puntos, referencias y leyenda
    top5_items = [
        (float(x["cpa_dist_km"]), float(x["site_wind_10min_ms"]), f"{x['name']} ({x['season']})")
        for x in impacts
        if x["sid"] in top5_sids
    ]
    all_pts = [(float(x["cpa_dist_km"]), float(x["site_wind_10min_ms"])) for x in impacts]
    _place_non_overlapping_labels(ax2, top5_items, all_pts, x_max=x_lim_hi, y_max=y_lim_hi)

    fig.tight_layout(rect=[0, 0.045, 1, 1], w_pad=2.2)
    fig.text(0.99, 0.01, t["credit"], ha="right", va="bottom", fontsize=7.2, color=SLATE, style="italic")

    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(dest)
    plt.close(fig)
    return dest