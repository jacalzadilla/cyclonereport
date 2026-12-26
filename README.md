# cyclonereport

**`cyclonereport`** es un paquete modular en Python para automatizar el análisis global de **climatología, reconstrucción paramétrica y amenaza extrema de ciclones tropicales** a partir de **NOAA IBTrACS v04r01**, generando informes editoriales trilingües en **PDF (LaTeX)**, libros de **Excel** localizados (8 pestañas), capas **GeoJSON**, paquetes de datos de ingeniería y trazabilidad documental en **SQLite**.

Forma parte de la suite metoceánica junto con `climareport` (régimen medio y operabilidad) y `extremereport` (valores extremos de reanálisis), cubriendo específicamente la amenaza ciclónica que los reanálisis globales subestiman en el núcleo de huracanes y tifones intensos.

---

## Características principales

* **Cobertura global sin credenciales:** descarga automática por HTTPS y caché compartida (`SHARED_CACHE_DIR`) de **NOAA IBTrACS v04r01** en modos `since1980` (era satelital homogénea), `basin` (histórico completo con autodetección de cuenca) o `ALL`.
* **Homogeneización global de vientos:** prioriza `USA_WIND` (1 min sostenido) y estandariza respaldos `WMO_WIND` por agencia mediante los factores OMM de Harper et al. (2010), reportando simultáneamente la escala **Saffir-Simpson (1 min)** y el viento sostenido de ingeniería **$U_{10}$ (10 min)**.
* **Geometría fina de trayectorias:** interpolación a $\Delta t = 15\text{ min}$ con desenvolvimiento sobre el antimeridiano ($\pm 180^\circ$) para obtener el punto exacto de máxima aproximación (**CPA**), velocidad de traslación ($V_f$), rumbo, sector de procedencia (16 rumbos) y semicírculo de paso (**peligroso** vs. **navegable**, con inversión automática entre Hemisferio Norte y Hemisferio Sur).
* **Climatología y modelo de Poisson:** conteo por anillos concéntricos (`50, 100, 200, 300 km`), tasas anuales ($\lambda$), periodos de retorno de paso, probabilidad de ocurrencia en vida útil ($L = 25, 50, 100\text{ años}$), estacionalidad mensual/quincenal, rosa de aproximación y tendencia anual (Mann–Kendall + Theil–Sen).
* **Reconstrucción paramétrica en la coordenada del sitio:**
  * Perfil radial de viento y presión de **Holland (1980 / 2008)** con parámetro $B$ (`vickery2000`, `holland2008` o `fixed`), asimetría vectorial de traslación y ángulo de convergencia ($20^\circ$).
  * Estimación empírica de respaldo para $R_{mw}$ (**Willoughby & Rahn, 2004** / **Knaff et al., 2007**) y presión central cuando faltan en IBTrACS.
  * Sobreelevación por barómetro inverso ($\Delta \eta_{\text{IB}} = \Delta P / (\rho_w g)$), oleaje ciclónico paramétrico en aguas profundas (**Young, 1988 / 2017**) y duración de exposición sobre 34, 50 y 64 kt.
* **Recurrencia extrema local (POT-GPD) y huracanes de diseño:** ajuste MLE con respaldo automático a L-Moments y *bootstrap* paramétrico (IC 95 %) para $U_{10}$ y $\Delta P$ en el sitio, catálogo Top $N$ histórico y tabla de **huracanes de diseño** (históricos de calibración + sintéticos $T_{50}$ y $T_{100}$) listos para forzar modelos hidrodinámicos (Delft3D, SHYFEM, SWASH o SFINCS).
* **Guardarraíles físicos y estadísticos:** alertas automáticas localizadas (`es`, `en`, `fr`) por baja actividad ciclónica, muestra insuficiente para POT-GPD, inclusión de era pre-satelital (< 1980), proporción elevada de $R_{mw}$ estimados y horizonte de extrapolación.
* **Entregables comerciales completos:**
  * **7 figuras vectoriales** por idioma (`es`, `en`, `fr`) incluyendo mapa regional Saffir-Simpson y mapa local **OpenStreetMap** con anillos geodésicos y Top 5.
  * **PDF editorial trilingüe** (LaTeX + Jinja2) con identidad visual unificada, portada con logotipo automático (`templates/latex/assets/cyclonereport_logo.png`) y soporte opcional de logotipo de cliente.
  * **Libro Excel (`.xlsx`)** localizado con 8 pestañas técnicas.
  * **Capa GIS `cyclone_tracks.geojson`** lista para QGIS / ArcGIS.
  * **`data_bundle.zip`** (7 CSVs + GeoJSON + Excel + `metadata_audit.json`).
  * **`tc_results.json`** para recompilación instantánea (`--from-json`) sin recalcular *bootstrap*.
  * **Registro SQLite** con folios trazables `TC-YYYYMMDD-XXXXXX-ES/EN/FR`.

---

## Requisitos previos

* **Python 3.10+** (recomendado **Conda / Miniconda** con `conda-forge`).
* **Distribución LaTeX** con `pdflatex` en el `PATH` (en Windows: **MiKTeX**; en Linux/macOS: **TeX Live**) si se desea compilar PDF automáticamente.

---

## Instalación

```powershell
# 1. Clonar el repositorio y entrar a la carpeta
git clone [https://github.com/jacalzadilla/cyclonereport.git](https://github.com/jacalzadilla/cyclonereport.git)
cd cyclonereport

# 2. Crear y activar el entorno Conda
conda env create -f environment.yml
conda activate cyclonereport

# 3. Instalar el paquete en modo editable (habilita el comando `cyclonereport`)
python -m pip install -e .

# 4. Configurar variables de entorno locales (caché compartida y registro SQLite)
Copy-Item .env.example .env
```

Variables principales en `.env`:

```env
SHARED_CACHE_DIR=../climareport/data/cache
CYCLONEREPORT_REGISTRY_DB=output/cyclonereport_registry.sqlite
PDFLATEX_BIN=pdflatex
```

---

## Uso rápido

### 1. Ejecución directa por coordenadas (sin YAML)

```powershell
cyclonereport `
  --lat 21.1619 `
  --lon -86.8515 `
  --site "Cancún — Zona Hotelera" `
  --id "CANCUN-TC" `
  --radii 50,100,200,300 `
  --bootstrap 1000 `
  --basemap osm `
  --client "Nombre del Cliente" `
  --lang all
```

### 2. Ejecución mediante archivo de pedido YAML

Clona `config/pedido_template.yaml`, edita únicamente los datos del cliente y ejecuta:

```powershell
Copy-Item config/pedido_template.yaml config/pedidos/mi_proyecto.yaml
cyclonereport --config config/pedidos/mi_proyecto.yaml --lang all
```

*(Todo parámetro omitido en el YAML del pedido hereda automáticamente los valores técnicos de `config/default_tc.yaml`.)*

### 3. Recompilación rápida sin recalcular (`--from-json`)

Útil para ajustar idioma, cliente, logotipo o plantillas LaTeX en pocos segundos reutilizando `tc_results.json` y las figuras existentes:

```powershell
cyclonereport `
  --from-json output/CANCUN-TC/tc_results.json `
  --skip-figures `
  --client "Cliente Actualizado S.A." `
  --lang all
```

### Opciones principales de la CLI

| Bandera | Descripción |
| :--- | :--- |
| `--lat`, `--lon` | Coordenadas del sitio en grados decimales |
| `--site`, `--id` | Nombre editorial del sitio e identificador de carpeta/proyecto |
| `-c`, `--config` | Archivo YAML del pedido (opcional) |
| `--lang` | Idioma(s) de salida: `es`, `en`, `fr`, lista (`es,en`) o `all` |
| `--scope` | Alcance IBTrACS: `since1980` (defecto), `basin` o `ALL` |
| `--start-year`, `--end-year` | Ventana temporal de análisis |
| `--radii` | Radios concéntricos en km (ej. `50,100,200,300`) |
| `--primary-radius`, `--parametric-radius` | Radio climatológico principal y radio máximo de Holland (km) |
| `--return-periods` | Periodos de retorno en años (ej. `10,25,50,100,200`) |
| `--bootstrap` | Número de réplicas *bootstrap* para IC 95 % |
| `--basemap`, `--osm-zoom` | Mapa base local: `osm`, `coastline` o `none` |
| `--client`, `--client-ref`, `--logo`, `--client-logo` | Personalización de portada |
| `--from-json`, `--skip-figures` | Recompila entregables desde `tc_results.json` |
| `--no-pdf`, `--no-excel`, `--no-geojson`, `--no-bundle`, `--no-registry` | Control granular de entregables |

---

## Estructura de salidas

Cada ejecución genera una carpeta `output/<PROJECT_ID>/` con:

```text
output/<PROJECT_ID>/
├── cyclonereport_<ID>_es.pdf        # Informes PDF editoriales (es / en / fr)
├── cyclonereport_<ID>_en.pdf
├── cyclonereport_<ID>_fr.pdf
├── cyclonereport_<ID>_es.xlsx       # Libros Excel localizados (8 pestañas)
├── cyclonereport_<ID>_en.xlsx
├── cyclonereport_<ID>_fr.xlsx
├── cyclone_tracks.geojson           # Sitio + trayectorias filtradas para QGIS/ArcGIS
├── data_bundle.zip                  # CSVs de ingeniería + GeoJSON + Excel + auditoría
├── tc_results.json                  # Resultados completos serializados (--from-json)
├── figures/{es,en,fr}/              # 7 figuras vectoriales por idioma
└── latex/{es,en,fr}/                # Fuentes .tex y logs de compilación
```

---

## Arquitectura del repositorio

```text
cyclonereport/
├── config/
│   ├── default_tc.yaml              # Configuración técnica base
│   └── pedido_template.yaml         # Plantilla liviana para encargos de clientes
├── src/cyclonereport/
│   ├── config.py                    # Validación YAML/CLI, .env y hash determinista
│   ├── downloader.py                # Descarga HTTPS y caché IBTrACS v04r01
│   ├── loaders.py                   # Limpieza, homogeneización de vientos y filtro espacial
│   ├── analysis/
│   │   ├── track_geometry.py        # Interpolación 15 min, CPA, Vf, rumbo y cuadrante
│   │   ├── climatology.py           # Matriz radio-categoría, Poisson, estacionalidad y rosa
│   │   ├── parametric.py            # Holland (1980/2008), Rmw empírico, Young (2017) e IB
│   │   ├── recurrence.py            # POT-GPD (MLE/L-Moments) + bootstrap paramétrico
│   │   ├── design_storms.py         # Catálogo Top N y escenarios sintéticos de diseño
│   │   ├── guardrails.py            # Alertas físicas/estadísticas localizables
│   │   └── pipeline.py              # Orquestador -> TCResult + tc_results.json
│   ├── plotting/                    # 7 figuras vectoriales trilingües (estilo editorial)
│   ├── reporting/                   # PDF/LaTeX, Excel (8 pestañas), GeoJSON/ZIP y SQLite
│   └── main.py                      # Punto de entrada CLI
├── templates/latex/
│   ├── main.tex.j2                  # Marco editorial maestro (portada, índices, referencias)
│   ├── body_{es,en,fr}.tex.j2       # Cuerpos narrativos localizados
│   └── assets/                      # cyclonereport_logo.png
└── tests/                           # Suite de pruebas unitarias (pytest)
```

---

## Pruebas

```powershell
pytest -v
```

---

## Atribución de datos y descargo técnico

* **NOAA IBTrACS v04r01:** Gahtan, J., Knapp, K. R., Schreck, C. J., Diamond, H. J., Kossin, J. P., & Kruk, M. C. (2024). *International Best Track Archive for Climate Stewardship (IBTrACS) Project, Version 4r01*. NOAA NCEI. DOI: `10.25921/82ty-9e16`.
* **OpenStreetMap:** cuando se emplea `--basemap osm`, la cartografía de fondo proviene de © OpenStreetMap contributors (licencia ODbL).
* **Alcance de ingeniería:** los campos paramétricos de viento (Holland), oleaje (Young) y barómetro inverso asumen condiciones de mar abierto sin resolución de batimetría somera, fricción terrestre ni apilamiento por viento (*wind setup*). Para diseño definitivo de obras costeras deben utilizarse los parámetros de huracanes de diseño exportados como forzamiento en modelos numéricos dedicados (Delft3D, SHYFEM, SWASH o SFINCS).