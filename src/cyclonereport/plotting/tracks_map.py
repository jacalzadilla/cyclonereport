"""Mapa regional de trayectorias históricas y mapa local OSM con anillos concéntricos y Top 5."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import cartopy.crs as ccrs
import cartopy.feature as cfeature
import cartopy.io.img_tiles as cimgt
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.collections import LineCollection
from matplotlib.lines import Line2D

from cyclonereport.loaders import EARTH_RADIUS_KM
from cyclonereport.plotting.style import (
    NAVY,
    PLOT_I18N,
    SLATE,
    SS_COLORS,
    SS_ORDER,
    TOP5_COLORS,
    apply_editorial_style,
    wind_kt_to_ss_cat,
    wrap_plot_title,
)

logger = logging.getLogger(__name__)


def _geodesic_circle(lat_deg: float, lon_deg: float, radius_km: float, n_pts: int = 180) -> tuple[np.ndarray, np.ndarray]:
    """Calcula las coordenadas (lon, lat) de un círculo geodésico exacto alrededor de (lat, lon)."""
    ang = radius_km / EARTH_RADIUS_KM
    lat1 = np.radians(lat_deg)
    lon1 = np.radians(lon_deg)
    bearings = np.linspace(0.0, 2.0 * np.pi, n_pts)

    lat2 = np.arcsin(np.sin(lat1) * np.cos(ang) + np.cos(lat1) * np.sin(ang) * np.cos(bearings))
    lon2 = lon1 + np.arctan2(
        np.sin(bearings) * np.sin(ang) * np.cos(lat1),
        np.cos(ang) - np.sin(lat1) * np.sin(lat2),
    )
    lons = ((np.degrees(lon2) + 180.0) % 360.0) - 180.0
    lats = np.degrees(lat2)
    return lons, lats


def _add_geodesic_rings(
    ax: Any,
    lat: float,
    lon: float,
    radii_km: list[float],
    primary_r: float,
    *,
    label_angle_deg: float = 45.0,
) -> None:
    """Dibuja anillos concéntricos geodésicos con etiquetas limpias."""
    sorted_radii = sorted(radii_km)
    n_rings = len(sorted_radii)
    for ring_idx, r in enumerate(sorted_radii):
        c_lons, c_lats = _geodesic_circle(lat, lon, float(r))
        is_prim = abs(float(r) - float(primary_r)) < 1e-6
        # Evitar trazos que crucen el borde ±180°
        if np.any(np.abs(np.diff(c_lons)) > 180.0):
            continue
        ax.plot(
            c_lons,
            c_lats,
            transform=ccrs.PlateCarree(),
            color=NAVY if is_prim else SLATE,
            linestyle="-" if is_prim else "--",
            linewidth=1.3 if is_prim else 0.9,
            alpha=0.9 if is_prim else 0.75,
            zorder=5,
        )
        # Alternar ligeramente el ángulo en anillos interiores para evitar colisión entre etiquetas
        if n_rings >= 3 and ring_idx == 0:
            ang_deg = label_angle_deg + 28.0
        elif n_rings >= 3 and ring_idx == 1:
            ang_deg = label_angle_deg - 12.0
        else:
            ang_deg = label_angle_deg
        idx = int(round((ang_deg % 360.0) / 360.0 * (len(c_lons) - 1)))
        ax.text(
            c_lons[idx],
            c_lats[idx],
            f"{int(r)} km",
            transform=ccrs.PlateCarree(),
            fontsize=7.5,
            fontweight="bold" if is_prim else "normal",
            color=NAVY if is_prim else SLATE,
            ha="left",
            va="bottom",
            bbox={"boxstyle": "round,pad=0.14", "facecolor": "white", "edgecolor": "none", "alpha": 0.80},
            zorder=7,
        )


def _auto_osm_zoom(extent_deg: float) -> int:
    if extent_deg <= 0.4:
        return 10
    if extent_deg <= 1.2:
        return 8
    if extent_deg <= 3.0:
        return 7
    return 6


def _add_coastline_base(ax: Any) -> None:
    ax.add_feature(cfeature.OCEAN.with_scale("10m"), facecolor="#EAF2F8", zorder=0)
    ax.add_feature(cfeature.LAND.with_scale("10m"), facecolor="#F4F4F0", edgecolor="#8B98A5", linewidth=0.6, zorder=1)
    ax.add_feature(cfeature.BORDERS.with_scale("10m"), linestyle=":", linewidth=0.5, edgecolor="#94A3B8", zorder=2)
    ax.add_feature(cfeature.COASTLINE.with_scale("10m"), linewidth=0.7, edgecolor="#475569", zorder=2)


def plot_regional_tracks(
    payload: dict[str, Any],
    output_path: str | Path,
    *,
    language: str = "es",
) -> Path:
    """Figura 1: Mapa regional de trayectorias históricas coloreadas por categoría Saffir-Simpson."""
    apply_editorial_style()
    lang = language if language in PLOT_I18N else "es"
    t = PLOT_I18N[lang]

    meta = payload["metadata"]
    lat = float(meta["coordinates"]["lat"])
    lon = float(meta["coordinates"]["lon"])
    radii = [float(r) for r in meta.get("radii_km", [50, 100, 200, 300])]
    primary_r = float(meta.get("primary_radius_km", 200))
    tracks = payload.get("tracks_for_maps", [])

    ext = float((meta.get("plotting") or {}).get("regional_extent_deg", 6.0))
    ext_lon = ext * 1.25

    fig = plt.figure(figsize=(8.6, 5.8))
    ax = fig.add_subplot(1, 1, 1, projection=ccrs.PlateCarree())
    ax.set_extent([lon - ext_lon, lon + ext_lon, max(-85.0, lat - ext), min(85.0, lat + ext)], crs=ccrs.PlateCarree())
    _add_coastline_base(ax)

    gl = ax.gridlines(draw_labels=True, linewidth=0.5, color="#CBD5E1", alpha=0.75, linestyle="--")
    gl.top_labels = False
    gl.right_labels = False
    gl.xlabel_style = {"size": 8, "color": SLATE}
    gl.ylabel_style = {"size": 8, "color": SLATE}

    # Trazar segmentos coloreados por categoría instantánea (ordenados de más débil a más intenso)
    segments: list[list[tuple[float, float]]] = []
    colors: list[str] = []
    widths: list[float] = []

    for trk in tracks:
        pts = trk.get("points", [])
        for i in range(len(pts) - 1):
            p0, p1 = pts[i], pts[i + 1]
            if abs(p1["lon"] - p0["lon"]) > 180.0:
                continue
            w = p0.get("w_kt") if p0.get("w_kt") is not None else p1.get("w_kt")
            cat = wind_kt_to_ss_cat(w)
            segments.append([(p0["lon"], p0["lat"]), (p1["lon"], p1["lat"])])
            colors.append(SS_COLORS.get(cat, SS_COLORS["UNK"]))
            widths.append(1.4 if cat in {"Cat 3", "Cat 4", "Cat 5"} else 0.85)

    if segments:
        lc = LineCollection(
            segments,
            colors=colors,
            linewidths=widths,
            alpha=0.72,
            transform=ccrs.PlateCarree(),
            zorder=3,
        )
        ax.add_collection(lc)

    # Anillos concéntricos y marcador del sitio
    _add_geodesic_rings(ax, lat, lon, radii, primary_r, label_angle_deg=40.0)
    ax.scatter(
        [lon],
        [lat],
        transform=ccrs.PlateCarree(),
        marker="*",
        s=190,
        facecolor="#FACC15",
        edgecolor=NAVY,
        linewidth=1.1,
        zorder=8,
        label=t["site"],
    )

    handles = [
        Line2D([0], [0], color=SS_COLORS[c], lw=2.2, label=c)
        for c in SS_ORDER
    ]
    handles.append(
        Line2D([0], [0], marker="*", color="none", markerfacecolor="#FACC15", markeredgecolor=NAVY, markersize=9, label=t["site"])
    )
    ax.legend(
        handles=handles,
        loc="lower left",
        ncol=4,
        framealpha=0.92,
        fontsize=7.6,
        handlelength=1.4,
        columnspacing=0.9,
    )

    title_txt = wrap_plot_title(
        t["fig01_title"].format(site=meta["site_name"], y0=meta["start_year"], y1=meta["end_year"]),
        max_chars=74,
    )
    sub_txt = t["fig01_sub"].format(rmax=max(radii), n_tracks=len(tracks))
    ax.annotate(
        sub_txt,
        xy=(0.5, 1.0),
        xycoords="axes fraction",
        xytext=(0, 7),
        textcoords="offset points",
        ha="center",
        va="bottom",
        fontsize=8.5,
        color=SLATE,
        annotation_clip=False,
    )
    ax.annotate(
        title_txt,
        xy=(0.5, 1.0),
        xycoords="axes fraction",
        xytext=(0, 23),
        textcoords="offset points",
        ha="center",
        va="bottom",
        fontsize=11.0,
        fontweight="bold",
        color=NAVY,
        annotation_clip=False,
    )
    ax.annotate(
        t["credit"],
        xy=(1.0, 0.0),
        xycoords="axes fraction",
        xytext=(0, -24),
        textcoords="offset points",
        ha="right",
        va="top",
        fontsize=7.2,
        color=SLATE,
        style="italic",
        annotation_clip=False,
    )

    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(dest)
    plt.close(fig)
    return dest


def plot_local_tracks_osm(
    payload: dict[str, Any],
    output_path: str | Path,
    *,
    language: str = "es",
    basemap: str | None = None,
    osm_zoom: int | str | None = None,
) -> Path:
    """Figura 2: Detalle local con fondo OSM, anillos de influencia y Top 5 ciclones en el sitio."""
    apply_editorial_style()
    lang = language if language in PLOT_I18N else "es"
    t = PLOT_I18N[lang]

    meta = payload["metadata"]
    lat = float(meta["coordinates"]["lat"])
    lon = float(meta["coordinates"]["lon"])
    radii = [float(r) for r in meta.get("radii_km", [50, 100, 200, 300])]
    primary_r = float(meta.get("primary_radius_km", 200))
    plot_cfg = meta.get("plotting") or {}

    use_basemap = (basemap or plot_cfg.get("basemap") or "osm").lower()
    ext = float(plot_cfg.get("local_extent_deg", 2.5))
    ext_lon = ext * 1.2

    osm_used = False
    if use_basemap == "osm":
        try:
            tiler = cimgt.OSM(cache=True)
            proj = tiler.crs
            zoom_cfg = osm_zoom if osm_zoom is not None else plot_cfg.get("osm_zoom", "auto")
            zoom = _auto_osm_zoom(ext) if str(zoom_cfg).lower() == "auto" else int(zoom_cfg)
            fig = plt.figure(figsize=(8.6, 6.0))
            ax = fig.add_subplot(1, 1, 1, projection=proj)
            ax.set_extent([lon - ext_lon, lon + ext_lon, max(-85.0, lat - ext), min(85.0, lat + ext)], crs=ccrs.PlateCarree())
            ax.add_image(tiler, zoom, alpha=0.82)
            osm_used = True
        except Exception as exc:
            logger.warning("No se pudo cargar mapa base OSM (%s); usando línea de costa vectorial.", exc)
            plt.close("all")

    if not osm_used:
        fig = plt.figure(figsize=(8.6, 6.0))
        ax = fig.add_subplot(1, 1, 1, projection=ccrs.PlateCarree())
        ax.set_extent([lon - ext_lon, lon + ext_lon, max(-85.0, lat - ext), min(85.0, lat + ext)], crs=ccrs.PlateCarree())
        if use_basemap != "none":
            _add_coastline_base(ax)

    gl = ax.gridlines(draw_labels=True, linewidth=0.5, color="#94A3B8", alpha=0.65, linestyle="--")
    gl.top_labels = False
    gl.right_labels = False
    gl.xlabel_style = {"size": 8, "color": SLATE}
    gl.ylabel_style = {"size": 8, "color": SLATE}

    top_storms = payload.get("top_storms", [])[:5]
    top_sids = [s["sid"] for s in top_storms]
    top_map = {s["sid"]: (idx, s) for idx, s in enumerate(top_storms)}
    tracks = payload.get("tracks_for_maps", [])

    # Trayectorias de fondo en gris discreto
    for trk in tracks:
        if trk["sid"] in top_map:
            continue
        pts = trk.get("points", [])
        if len(pts) < 2:
            continue
        lons = np.array([p["lon"] for p in pts], dtype=float)
        lats = np.array([p["lat"] for p in pts], dtype=float)
        if np.any(np.abs(np.diff(lons)) > 180.0):
            continue
        ax.plot(lons, lats, transform=ccrs.PlateCarree(), color="#64748B", linewidth=0.75, alpha=0.35, zorder=3)

    # Top 5 resaltados
    legend_handles: list[Line2D] = [
        Line2D([0], [0], color="#64748B", lw=1.0, alpha=0.6, label=t["fig02_other"].format(rmax=max(radii)))
    ]
    tracks_by_sid = {trk["sid"]: trk for trk in tracks}
    for idx, sid in enumerate(top_sids):
        trk = tracks_by_sid.get(sid)
        st_info = top_map[sid][1]
        if not trk:
            continue
        pts = trk.get("points", [])
        lons = np.array([p["lon"] for p in pts], dtype=float)
        lats = np.array([p["lat"] for p in pts], dtype=float)
        color = TOP5_COLORS[idx % len(TOP5_COLORS)]
        ax.plot(lons, lats, transform=ccrs.PlateCarree(), color=color, linewidth=2.3, alpha=0.95, zorder=6)
        lbl = f"#{idx+1} {st_info['name']} ({st_info['season']}) — {st_info['site_wind_10min_ms']:.1f} m/s"
        legend_handles.append(Line2D([0], [0], color=color, lw=2.3, label=lbl))

    # Anillos que caben visualmente en el zoom local
    local_radii = [r for r in radii if r <= max(primary_r, 200.0)] or radii[:2]
    _add_geodesic_rings(ax, lat, lon, local_radii, primary_r, label_angle_deg=55.0)

    ax.scatter(
        [lon],
        [lat],
        transform=ccrs.PlateCarree(),
        marker="*",
        s=210,
        facecolor="#FACC15",
        edgecolor=NAVY,
        linewidth=1.2,
        zorder=9,
    )

    # Caja informativa del sitio
    prim_row = next(
        (r for r in payload["climatology"]["radii_matrix"] if abs(float(r["radius_km"]) - primary_r) < 1e-6),
        None,
    )
    n_prim = int(prim_row["total_storms"]) if prim_row else 0
    box_txt = t["fig02_box"].format(
        lat=lat, lon=lon, y0=meta["start_year"], y1=meta["end_year"], ny=meta["n_years"], rprim=primary_r, nprim=n_prim
    )
    ax.text(
        0.02,
        0.97,
        box_txt,
        transform=ax.transAxes,
        va="top",
        ha="left",
        fontsize=7.8,
        color=NAVY,
        bbox={"boxstyle": "round,pad=0.35", "facecolor": "white", "edgecolor": NAVY, "linewidth": 0.8, "alpha": 0.92},
        zorder=10,
    )

    ax.legend(handles=legend_handles, loc="lower left", fontsize=7.5, framealpha=0.93)
    ax.set_title(
        wrap_plot_title(t["fig02_title"].format(site=meta["site_name"]), max_chars=66),
        pad=12,
        fontsize=10.8,
    )
    ax.annotate(
        t["credit_osm"] if osm_used else t["credit"],
        xy=(1.0, 0.0),
        xycoords="axes fraction",
        xytext=(0, -24),
        textcoords="offset points",
        ha="right",
        va="top",
        fontsize=7.1,
        color=SLATE,
        style="italic",
        annotation_clip=False,
    )

    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(dest)
    plt.close(fig)
    return dest