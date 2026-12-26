"""Estilos globales minimalistas (paleta azulmarino/grissuave y escala oficial Saffir-Simpson)."""

from __future__ import annotations

import textwrap
from typing import Any

import matplotlib as mpl
import numpy as np

# Paleta editorial compartida con climareport y extremereport
NAVY = "#143D59"
SLATE = "#5A626A"
LIGHT_BG = "#F5F8FB"
GRID_COLOR = "#D8E0E8"
ACCENT_TEAL = "#1F7A8C"
ACCENT_CORAL = "#C0392B"
DANGEROUS_COLOR = "#B91C1C"
NAVIGABLE_COLOR = "#1D4ED8"

# Escala oficial Saffir-Simpson (colores diferenciables en PDF e impresión)
SS_ORDER = ("TD", "TS", "Cat 1", "Cat 2", "Cat 3", "Cat 4", "Cat 5")
SS_COLORS: dict[str, str] = {
    "TD": "#6495ED",
    "TS": "#2A9D8F",
    "Cat 1": "#E9C46A",
    "Cat 2": "#F4A261",
    "Cat 3": "#E76F51",
    "Cat 4": "#D62828",
    "Cat 5": "#7B2CBF",
    "UNK": "#94A3B8",
}

TOP5_COLORS = ("#B91C1C", "#D97706", "#0F766E", "#1D4ED8", "#7E22CE")


def apply_editorial_style() -> None:
    """Configura matplotlib con el estilo vectorial editorial de la suite."""
    mpl.use("Agg", force=False)
    mpl.rcParams.update(
        {
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "axes.edgecolor": "#94A3B8",
            "axes.linewidth": 0.8,
            "axes.titlesize": 11,
            "axes.titleweight": "bold",
            "axes.titlecolor": NAVY,
            "axes.labelsize": 9.5,
            "axes.labelcolor": "#1E293B",
            "xtick.labelsize": 8.5,
            "ytick.labelsize": 8.5,
            "xtick.color": SLATE,
            "ytick.color": SLATE,
            "grid.color": GRID_COLOR,
            "grid.linestyle": "--",
            "grid.linewidth": 0.6,
            "grid.alpha": 0.85,
            "legend.frameon": True,
            "legend.facecolor": "white",
            "legend.edgecolor": "#CBD5E1",
            "legend.fontsize": 8.0,
            "font.family": "sans-serif",
            "font.sans-serif": ["DejaVu Sans", "Arial", "Helvetica"],
            "savefig.bbox": "tight",
            "savefig.dpi": 300,
            "pdf.fonttype": 42,
        }
    )


def wind_kt_to_ss_cat(wind_kt: float | None) -> str:
    if wind_kt is None or not np.isfinite(wind_kt):
        return "UNK"
    w = float(wind_kt)
    if w < 34.0:
        return "TD"
    if w < 64.0:
        return "TS"
    if w < 83.0:
        return "Cat 1"
    if w < 96.0:
        return "Cat 2"
    if w < 113.0:
        return "Cat 3"
    if w < 137.0:
        return "Cat 4"
    return "Cat 5"


def localize_sector_label(sector: str, lang: str) -> str:
    return sector.replace("W", "O") if lang in {"es", "fr"} else sector


def wrap_plot_title(title: str, max_chars: int = 46) -> str:
    """Divide títulos largos en dos líneas equilibradas para evitar solapamientos entre paneles."""
    if len(title) <= max_chars or "\n" in title:
        return title
    spaces = [i for i, ch in enumerate(title) if ch == " "]
    if spaces:
        mid = len(title) / 2.0
        split_at = min(spaces, key=lambda idx: abs(idx - mid))
        left = title[:split_at].strip()
        right = title[split_at + 1 :].strip()
        if len(left) <= max_chars and len(right) <= max_chars:
            return f"{left}\n{right}"
    return textwrap.fill(title, width=max_chars)


PLOT_I18N: dict[str, dict[str, Any]] = {
    "es": {
        "months": ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"],
        "credit": "Datos: NOAA IBTrACS v04r01",
        "credit_osm": "Datos: NOAA IBTrACS v04r01 | Mapa base: © OpenStreetMap contributors",
        "site": "Sitio de estudio",
        "fig01_title": "Trayectorias históricas de ciclones tropicales — {site} ({y0}–{y1})",
        "fig01_sub": "Radio de filtrado: ≤ {rmax:.0f} km | N = {n_tracks} sistemas | Escala Saffir-Simpson (1-min)",
        "fig02_title": "Detalle local, anillos de influencia y Top 5 ciclones — {site}",
        "fig02_other": "Otras trayectorias (≤ {rmax:.0f} km)",
        "fig02_box": "Sitio: {lat:.4f}°, {lon:.4f}°\nPeriodo: {y0}–{y1} ({ny} años)\n≤ {rprim:.0f} km: {nprim} sistemas",
        "fig03_a_title": "(a) Estacionalidad mensual (≤ {rprim:.0f} km)",
        "fig03_b_title": "(b) Frecuencia anual y tendencia ({y0}–{y1})",
        "fig03_ylabel": "Número de ciclones",
        "fig03_xlabel_year": "Temporada (año)",
        "fig03_ts": "Tormenta Tropical (TS)",
        "fig03_cat12": "Huracán Cat 1–2",
        "fig03_cat35": "Huracán Mayor (Cat 3–5)",
        "fig03_all_bar": "Todos (TS+)",
        "fig03_hurr_bar": "Huracanes (Cat 1+)",
        "fig03_ma5": "Media móvil 5 años",
        "fig03_trend_txt": "Kendall τ = {tau:+.2f} (p = {p:.3f})\nTheil-Sen: {slope:+.2f} ev./década",
        "fig04_title": "Rosa de dirección de aproximación (≤ {rprim:.0f} km)",
        "fig04_sub": "N = {nprim} sistemas | Sector dominante: {dom}",
        "fig05_a_title": "(a) Conteo histórico por radio y categoría Saffir-Simpson",
        "fig05_b_title": "(b) Probabilidad de al menos un paso en vida útil (modelo Poisson)",
        "fig05_xlabel_r": "Radio alrededor del sitio (km)",
        "fig05_ylabel_n": "Número de eventos ({y0}–{y1})",
        "fig05_xlabel_life": "Vida útil de la estructura L (años)",
        "fig05_ylabel_prob": "Probabilidad de ocurrencia P(N ≥ 1) [%]",
        "fig05_cat1_lbl": "Cat 1+ (≤ {r} km)",
        "fig05_cat3_lbl": "Cat 3+ (≤ {r} km)",
        "fig06_title": "Perfiles radiales de viento U10 (Holland) — Top 3 ciclones en sitio",
        "fig06_xlabel": "Distancia radial desde el centro del ciclón r (km)",
        "fig06_ylabel": "Viento sostenido 10-min U10 (m/s)",
        "fig06_dang": "Lado peligroso",
        "fig06_navi": "Lado navegable",
        "fig06_site_pt": "Sitio (r={r:.1f} km, U10={u:.1f} m/s)",
        "fig06_rmw": "Rmw = {rmw:.1f} km",
        "fig07_a_title": "(a) Curva de periodos de retorno de viento ciclónico en sitio (POT-GPD)",
        "fig07_b_title": "(b) Viento reconstruido U10 vs. distancia mínima (CPA)",
        "fig07_tr_xlabel": "Periodo de retorno Tr (años)",
        "fig07_u10_ylabel": "Viento sostenido 10-min en sitio U10 (m/s)",
        "fig07_cpa_xlabel": "Distancia mínima de aproximación CPA (km)",
        "fig07_fit": "Ajuste POT-GPD ({est}, ξ={xi:+.3f})",
        "fig07_ci": "IC 95 % (bootstrap)",
        "fig07_emp": "Eventos históricos (Weibull)",
        "fig07_insuff": "Muestra insuficiente para extrapolación POT-GPD\n(se muestran únicamente picos empíricos)",
        "fig07_cat1_ref": "Ref. Cat 1 (U10 ≈ 29.0 m/s)",
        "fig07_cat3_ref": "Ref. Cat 3 (U10 ≈ 43.5 m/s)",
        "dangerous": "Lado peligroso",
        "navigable": "Lado navegable",
    },
    "en": {
        "months": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
        "credit": "Data: NOAA IBTrACS v04r01",
        "credit_osm": "Data: NOAA IBTrACS v04r01 | Basemap: © OpenStreetMap contributors",
        "site": "Study site",
        "fig01_title": "Historical Tropical Cyclone Tracks — {site} ({y0}–{y1})",
        "fig01_sub": "Filter radius: ≤ {rmax:.0f} km | N = {n_tracks} systems | Saffir-Simpson scale (1-min)",
        "fig02_title": "Local Detail, Influence Rings, and Top 5 Cyclones — {site}",
        "fig02_other": "Other tracks (≤ {rmax:.0f} km)",
        "fig02_box": "Site: {lat:.4f}°, {lon:.4f}°\nPeriod: {y0}–{y1} ({ny} yr)\n≤ {rprim:.0f} km: {nprim} systems",
        "fig03_a_title": "(a) Monthly seasonality (≤ {rprim:.0f} km)",
        "fig03_b_title": "(b) Annual frequency and trend ({y0}–{y1})",
        "fig03_ylabel": "Number of cyclones",
        "fig03_xlabel_year": "Season (year)",
        "fig03_ts": "Tropical Storm (TS)",
        "fig03_cat12": "Hurricane Cat 1–2",
        "fig03_cat35": "Major Hurricane (Cat 3–5)",
        "fig03_all_bar": "All (TS+)",
        "fig03_hurr_bar": "Hurricanes (Cat 1+)",
        "fig03_ma5": "5-yr moving average",
        "fig03_trend_txt": "Kendall τ = {tau:+.2f} (p = {p:.3f})\nTheil-Sen: {slope:+.2f} ev./decade",
        "fig04_title": "Approach Direction Rose (≤ {rprim:.0f} km)",
        "fig04_sub": "N = {nprim} systems | Dominant sector: {dom}",
        "fig05_a_title": "(a) Historical counts by radius and Saffir-Simpson category",
        "fig05_b_title": "(b) Encounter probability over structure lifespan (Poisson model)",
        "fig05_xlabel_r": "Radius around study site (km)",
        "fig05_ylabel_n": "Number of events ({y0}–{y1})",
        "fig05_xlabel_life": "Structure design life L (years)",
        "fig05_ylabel_prob": "Exceedance probability P(N ≥ 1) [%]",
        "fig05_cat1_lbl": "Cat 1+ (≤ {r} km)",
        "fig05_cat3_lbl": "Cat 3+ (≤ {r} km)",
        "fig06_title": "Holland Radial Wind Profiles U10 — Top 3 Site Cyclones",
        "fig06_xlabel": "Radial distance from cyclone center r (km)",
        "fig06_ylabel": "10-min sustained wind U10 (m/s)",
        "fig06_dang": "Dangerous semicircle",
        "fig06_navi": "Navigable semicircle",
        "fig06_site_pt": "Site (r={r:.1f} km, U10={u:.1f} m/s)",
        "fig06_rmw": "Rmw = {rmw:.1f} km",
        "fig07_a_title": "(a) Site Cyclonic Wind Return-Level Curve (POT-GPD)",
        "fig07_b_title": "(b) Reconstructed Site Wind U10 vs. Closest Approach (CPA)",
        "fig07_tr_xlabel": "Return period Tr (years)",
        "fig07_u10_ylabel": "Site 10-min sustained wind U10 (m/s)",
        "fig07_cpa_xlabel": "Closest point of approach CPA (km)",
        "fig07_fit": "POT-GPD fit ({est}, ξ={xi:+.3f})",
        "fig07_ci": "95% CI (bootstrap)",
        "fig07_emp": "Historical events (Weibull)",
        "fig07_insuff": "Insufficient sample for POT-GPD extrapolation\n(empirical historical peaks shown only)",
        "fig07_cat1_ref": "Cat 1 equiv. (U10 ≈ 29.0 m/s)",
        "fig07_cat3_ref": "Cat 3 equiv. (U10 ≈ 43.5 m/s)",
        "dangerous": "Dangerous side",
        "navigable": "Navigable side",
    },
    "fr": {
        "months": ["Jan", "Fév", "Mar", "Avr", "Mai", "Juin", "Juil", "Aoû", "Sep", "Oct", "Nov", "Déc"],
        "credit": "Données : NOAA IBTrACS v04r01",
        "credit_osm": "Données : NOAA IBTrACS v04r01 | Fond de carte : © OpenStreetMap contributors",
        "site": "Site d'étude",
        "fig01_title": "Trajectoires historiques des cyclones tropicaux — {site} ({y0}–{y1})",
        "fig01_sub": "Rayon de filtrage : ≤ {rmax:.0f} km | N = {n_tracks} systèmes | Échelle Saffir-Simpson (1-min)",
        "fig02_title": "Détail local, anneaux d'influence et Top 5 cyclones — {site}",
        "fig02_other": "Autres trajectoires (≤ {rmax:.0f} km)",
        "fig02_box": "Site : {lat:.4f}°, {lon:.4f}°\nPériode : {y0}–{y1} ({ny} ans)\n≤ {rprim:.0f} km : {nprim} systèmes",
        "fig03_a_title": "(a) Saisonnalité mensuelle (≤ {rprim:.0f} km)",
        "fig03_b_title": "(b) Fréquence annuelle et tendance ({y0}–{y1})",
        "fig03_ylabel": "Nombre de cyclones",
        "fig03_xlabel_year": "Saison (année)",
        "fig03_ts": "Tempête Tropicale (TS)",
        "fig03_cat12": "Ouragan Cat 1–2",
        "fig03_cat35": "Ouragan Majeur (Cat 3–5)",
        "fig03_all_bar": "Tous (TS+)",
        "fig03_hurr_bar": "Ouragans (Cat 1+)",
        "fig03_ma5": "Moyenne mobile 5 ans",
        "fig03_trend_txt": "Kendall τ = {tau:+.2f} (p = {p:.3f})\nTheil-Sen : {slope:+.2f} év./décennie",
        "fig04_title": "Rose des directions d'approche (≤ {rprim:.0f} km)",
        "fig04_sub": "N = {nprim} systèmes | Secteur dominant : {dom}",
        "fig05_a_title": "(a) Effectifs historiques par rayon et catégorie Saffir-Simpson",
        "fig05_b_title": "(b) Probabilité de passage sur la durée de vie (modèle de Poisson)",
        "fig05_xlabel_r": "Rayon autour du site (km)",
        "fig05_ylabel_n": "Nombre d'événements ({y0}–{y1})",
        "fig05_xlabel_life": "Durée de vie de l'ouvrage L (ans)",
        "fig05_ylabel_prob": "Probabilité de dépassement P(N ≥ 1) [%]",
        "fig05_cat1_lbl": "Cat 1+ (≤ {r} km)",
        "fig05_cat3_lbl": "Cat 3+ (≤ {r} km)",
        "fig06_title": "Profils radiaux de vent U10 (Holland) — Top 3 cyclones sur site",
        "fig06_xlabel": "Distance radiale depuis le centre r (km)",
        "fig06_ylabel": "Vent soutenu 10-min U10 (m/s)",
        "fig06_dang": "Demi-cercle dangereux",
        "fig06_navi": "Demi-cercle maniable",
        "fig06_site_pt": "Site (r={r:.1f} km, U10={u:.1f} m/s)",
        "fig06_rmw": "Rmw = {rmw:.1f} km",
        "fig07_a_title": "(a) Courbe de périodes de retour du vent cyclonique sur site (POT-GPD)",
        "fig07_b_title": "(b) Vent reconstitué U10 vs distance minimale (CPA)",
        "fig07_tr_xlabel": "Période de retour Tr (ans)",
        "fig07_u10_ylabel": "Vent soutenu 10-min sur site U10 (m/s)",
        "fig07_cpa_xlabel": "Distance minimale d'approche CPA (km)",
        "fig07_fit": "Ajustement POT-GPD ({est}, ξ={xi:+.3f})",
        "fig07_ci": "IC 95 % (bootstrap)",
        "fig07_emp": "Événements historiques (Weibull)",
        "fig07_insuff": "Échantillon insuffisant pour l'extrapolation POT-GPD\n(pics empiriques historiques affichés uniquement)",
        "fig07_cat1_ref": "Réf. Cat 1 (U10 ≈ 29.0 m/s)",
        "fig07_cat3_ref": "Réf. Cat 3 (U10 ≈ 43.5 m/s)",
        "dangerous": "Côté dangereux",
        "navigable": "Côté maniable",
    },
}