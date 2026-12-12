"""Mapas en el formato de plancha de SERUANS (el mismo del EIA de Santo Tomás).

Hoja horizontal con doble marco, imagen satelital con coordenadas planas abajo y a la izquierda (CTM12 en Colombia,
UTM en los demás países), rosa de los vientos, dos mapas de localización (país por departamentos o estados y
municipios o estados alrededor del proyecto) y franja inferior con tres cajas: título y escala, convenciones
generales y convenciones temáticas.

Mapas del proyecto:
  mapa_punto_wrf.png     punto de extracción y celda del dominio de salida (d02 de 6 km o d03 de 2 km)
  mapa_dominios_wrf.png  dominios d01 (18 km), d02 (6 km) y d03 (2 km, opcional)
  mapa_coberturas.png    coberturas usadas en los parámetros de superficie (1 km y 10 x 10 km, 12 sectores)
  mapa_estaciones.png    estaciones (IDEAM, NOAA GHCNh o datos propios) usadas en la validación
"""
import warnings; warnings.filterwarnings("ignore")
import hashlib, io, math, os, textwrap
from pathlib import Path
import numpy as np, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patheffects as pe
from matplotlib.lines import Line2D
from matplotlib.patches import Patch, Rectangle, Circle, Polygon
import geopandas as gpd
from shapely.geometry import box, Point

CRS = 9377          # se cambia por proyecto con _usar(p): CTM12 en Colombia, UTM en los demás países
PAIS = "COL"
DATOS = Path(__file__).parent / "datos"
CACHE = Path(os.environ.get("METEO_DATOS", "/tmp")) / "satelite"
HALO = [pe.withStroke(linewidth=2, foreground="#222")]
C_PROY = "#e0218a"
plt.rcParams["font.family"] = "DejaVu Sans"

_capas = {}
def _capa(n):
    if n not in _capas: _capas[n] = gpd.read_file(DATOS / n)
    return _capas[n]

def _usar(p):
    global CRS, PAIS
    CRS = int(getattr(p, "epsg", 0) or 9377); PAIS = getattr(p, "pais", "") or "COL"


def _locales():
    """Límites locales en el CRS del proyecto: municipios en Colombia, estados o provincias en los demás países."""
    k = f"locales_{PAIS}_{CRS}"
    if k not in _capas:
        if PAIS == "COL":
            _capas[k] = _capa("municipios.gpkg").to_crs(CRS).rename(columns={"MPIO_CNMBR": "nombre"})
        else:
            E = _capa("latam_estados.gpkg"); _capas[k] = E.to_crs(CRS)
    return _capas[k]


def _gen():
    return [(Line2D([], [], color="#8a8a8a", lw=1.2, ls="--"), "Límite municipal" if PAIS == "COL" else "Límite de estado o provincia")]


def _xy(lat, lon):
    return gpd.GeoSeries([Point(lon, lat)], crs=4326).to_crs(CRS)[0]

# ------------------------------------------------------------------ geometría de la hoja
FW, FH = 11.69, 8.27
MAP = [.045, .285, .595, .675]
LOC1 = [.665, .64, .305, .32]
LOC2 = [.665, .285, .305, .325]
B1 = [.03, .03, .30, .21]; B2 = [.33, .03, .30, .21]; B3 = [.63, .03, .34, .21]
H_PROY = (Line2D([], [], ls="", marker="*", ms=13, mfc=C_PROY, mec="w", mew=.8), "Proyecto")
C_MPIO = "#eeeeee"
GEN = [(Line2D([], [], color="#8a8a8a", lw=1.2, ls="--"), "Límite municipal")]


def satelite(ext):
    """Mosaico de Esri World Imagery reproyectado a CTM12 (se guarda en caché)."""
    import requests
    from PIL import Image
    from rasterio.transform import from_bounds, from_origin
    from rasterio.warp import reproject, Resampling, transform_bounds
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / (hashlib.md5(str([round(v) for v in ext]).encode()).hexdigest()[:12] + ".npy")
    if f.exists(): return np.load(f)
    w = ext[2] - ext[0]; res = max(w / 2600, 2.0)
    W = int(w / res); H = int((ext[3] - ext[1]) / res)
    lon0, lat0, lon1, lat1 = transform_bounds(CRS, 4326, *ext)
    z = int(np.clip(round(math.log2(156543.03 * math.cos(math.radians((lat0 + lat1) / 2)) / res)), 3, 17))
    def tile(lon, lat):
        n = 2 ** z; return int((lon + 180) / 360 * n), int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
    x0, y1 = tile(lon0, lat0); x1, y0 = tile(lon1, lat1)
    mos = Image.new("RGB", ((x1 - x0 + 1) * 256, (y1 - y0 + 1) * 256)); s = requests.Session()
    for tx in range(x0, x1 + 1):
        for ty in range(y0, y1 + 1):
            try:
                r = s.get(f"https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{ty}/{tx}", timeout=30)
                mos.paste(Image.open(io.BytesIO(r.content)).convert("RGB"), ((tx - x0) * 256, (ty - y0) * 256))
            except Exception:
                pass
    R = 6378137.0; tsz = 2 * math.pi * R / 2 ** z
    src = np.array(mos).transpose(2, 0, 1); dst = np.zeros((3, H, W), np.uint8)
    reproject(src, dst, src_transform=from_origin(-math.pi * R + x0 * tsz, math.pi * R - y0 * tsz, tsz / 256, tsz / 256), src_crs="EPSG:3857",
              dst_transform=from_bounds(*ext, W, H), dst_crs=f"EPSG:{CRS}", resampling=Resampling.bilinear)
    img = dst.transpose(1, 2, 0); np.save(f, img); return img


def ajustar(ext):
    x0, y0, x1, y1 = ext; asp = (MAP[2] * FW) / (MAP[3] * FH)
    w, h = x1 - x0, y1 - y0; cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    if w / h < asp: w = h * asp
    else: h = w / asp
    return (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)


def _caja(fig, r):
    ax = fig.add_axes(r); ax.set_xticks([]); ax.set_yticks([]); ax.set_xlim(0, 1); ax.set_ylim(0, 1)
    for s in ax.spines.values(): s.set_lw(1); s.set_color("#222")
    return ax


def _norte(ax):
    r = ax.inset_axes([.875, .80, .11, .18]); r.set_xlim(-1.35, 1.35); r.set_ylim(-1.35, 1.35); r.set_aspect("equal"); r.axis("off")
    def punta(ang, L, w, c1, c2):
        a = math.radians(ang); px, py = L * math.sin(a), L * math.cos(a)
        lx, ly = w * math.sin(a - math.pi / 2), w * math.cos(a - math.pi / 2)
        r.add_patch(Polygon([[0, 0], [px, py], [lx, ly]], fc=c1, ec="#111", lw=.5, zorder=3))
        r.add_patch(Polygon([[0, 0], [px, py], [-lx, -ly]], fc=c2, ec="#111", lw=.5, zorder=3))
    for ang in (45, 135, 225, 315): punta(ang, .62, .16, "#ffffff", "#111111")
    for ang in (0, 90, 180, 270): punta(ang, 1.0, .22, "#111111", "#ffffff")
    r.add_patch(Circle((0, 0), .55, fc="none", ec="w", lw=.8, zorder=2))
    kw = dict(ha="center", va="center", color="w", fontsize=7.5, fontweight="bold", path_effects=[pe.withStroke(linewidth=2, foreground="#111")], zorder=4)
    r.text(0, 1.22, "N", **kw); r.text(0, -1.22, "S", **kw); r.text(1.22, 0, "E", **kw); r.text(-1.22, 0, "W", **kw)


def _coord(ax, ext):
    x0, y0, x1, y1 = ext
    p = next(s for s in [500, 1000, 2000, 2500, 5000, 10000, 20000, 25000, 50000, 100000, 200000, 250000, 500000] if (x1 - x0) / s <= 6)
    xs = np.arange(np.ceil(x0 / p) * p, x1, p); ys = np.arange(np.ceil(y0 / p) * p, y1, p)
    f = lambda v: f"{v:,.0f}".replace(",", ".")
    ax.set_xticks(xs); ax.set_yticks(ys); ax.set_xticklabels([f(v) for v in xs], fontsize=6.5)
    ax.set_yticklabels([f(v) for v in ys], fontsize=6.5, rotation=90, va="center")
    ax.tick_params(length=3, width=.6, direction="out")


def _escala(ax, ext):
    w = ext[2] - ext[0]; ancho_m = MAP[2] * FW * .0254
    L = max(x for x in [400, 800, 1000, 2000, 4000, 8000, 10000, 20000, 40000, 80000, 100000, 200000, 400000, 800000] if x <= w * .35)
    frac = L / w * (MAP[2] / B1[2]); x0 = .5 - frac / 2; y0 = .2; hgt = .055
    for i in range(4):
        ax.add_patch(Rectangle((x0 + i * frac / 4, y0), frac / 4, hgt, fc="k" if i % 2 == 0 else "w", ec="k", lw=.6))
    u = "m" if L < 5000 else "km"; fct = 1 if u == "m" else 1000
    for i in range(5):
        v = i * L / 4 / fct; s = f"{v:,.0f}".replace(",", ".") if u == "m" else f"{v:g}".replace(".", ",")
        ax.text(x0 + i * frac / 4, y0 + hgt + .03, s, ha="center", va="bottom", fontsize=6.5)
    ax.text(x0 + frac + .02, y0 + hgt / 2, u, ha="left", va="center", fontsize=6.5)
    den = w / ancho_m
    den = next((n for n in [5000, 10000, 15000, 20000, 25000, 30000, 40000, 50000, 75000, 100000, 150000, 200000, 250000, 300000, 400000, 500000, 750000,
                            1000000, 2000000, 2500000, 5000000, 10000000] if n >= den), den)
    from .region import nombre_crs
    ax.text(.5, .07, f"Escala 1:{den:,.0f}".replace(",", ".") + f" · {nombre_crs(CRS)}", ha="center", va="center", fontsize=6)


def _loc1_pais(fig, lat, lon):
    from .region import nombre_pais
    ax = fig.add_axes(LOC1); ax.set_facecolor("#cfe8f3")
    Pz = _capa("latam_paises.gpkg"); E = _capa("latam_estados.gpkg"); E = E[E.iso == PAIS].copy()
    x0, y0, x1, y1 = (E.total_bounds if len(E) else (lon - 8, lat - 8, lon + 8, lat + 8))
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2; r = LOC1[2] * FW / (LOC1[3] * FH)
    hw = max((x1 - x0) * .6, (y1 - y0) * .6 * r, 4); hh = hw / r
    Pz.plot(ax=ax, color="#f4efe6", edgecolor="#9e9e9e", lw=.4)
    pal = ["#f7c6c7", "#c9e4c5", "#fde2b8", "#d7d1f0", "#c8e6f5", "#f9f3b5", "#e6d3c3"]
    E["c"] = [pal[i % len(pal)] for i in range(len(E))]; E.plot(ax=ax, color=E.c, edgecolor="#8d8d8d", lw=.3)
    ax.plot(lon, lat, "o", ms=4.5, mfc="#e53935", mec="k", mew=.4, zorder=5)
    ax.annotate("PROYECTO", (lon, lat), xytext=(lon + hw * .35, lat + hh * .25), fontsize=5.5, fontweight="bold",
                arrowprops=dict(arrowstyle="-", color="k", lw=.6))
    ax.text(cx, y1 + (hh - (y1 - y0) / 2) * .25 if y1 < cy + hh * .9 else cy - hh * .9, nombre_pais(PAIS).upper(), fontsize=6,
            fontweight="bold", color="#37474f", ha="center")
    ax.set_xlim(cx - hw, cx + hw); ax.set_ylim(cy - hh, cy + hh); ax.set_aspect("auto"); ax.set_xticks([]); ax.set_yticks([])
    for s_ in ax.spines.values(): s_.set_lw(1); s_.set_color("#222")


def _loc1(fig, lat, lon):
    if PAIS != "COL":
        return _loc1_pais(fig, lat, lon)
    ax = fig.add_axes(LOC1); ax.set_facecolor("#cfe8f3")
    _capa("paises.gpkg").plot(ax=ax, color="#f4efe6", edgecolor="#9e9e9e", lw=.4)
    D = _capa("departamentos.gpkg").copy()
    pal = ["#f7c6c7", "#c9e4c5", "#fde2b8", "#d7d1f0", "#c8e6f5", "#f9f3b5", "#e6d3c3"]
    D["c"] = [pal[i % len(pal)] for i in range(len(D))]; D.plot(ax=ax, color=D.c, edgecolor="#8d8d8d", lw=.3)
    ax.plot(lon, lat, "o", ms=4.5, mfc="#e53935", mec="k", mew=.4, zorder=5)
    tx = -70.5 if lon < -72 else -79.5
    ax.annotate("PROYECTO", (lon, lat), xytext=(tx, lat + 1.6 if lat < 10 else lat - 2), fontsize=5.5, fontweight="bold",
                arrowprops=dict(arrowstyle="-", color="k", lw=.6))
    for t, x, y in [("MAR CARIBE", -78.8, 12.2), ("OCÉANO\nPACÍFICO", -80.6, 3.6), ("COLOMBIA", -73.4, 4.6), ("VENEZUELA", -66.8, 7.4),
                    ("ECUADOR", -79.2, -1.4), ("PERÚ", -74.5, -2.9), ("BRASIL", -68.3, -1.2), ("PANAMÁ", -80.4, 8.2)]:
        ax.text(x, y, t, fontsize=5, color="#37474f", ha="center", style="italic" if "MAR" in t or "OCÉ" in t else "normal",
                fontweight="bold" if t == "COLOMBIA" else "normal")
    ax.set_xlim(-82.5, -65.5); ax.set_ylim(-4.5, 13.2); ax.set_aspect("auto"); ax.set_xticks([]); ax.set_yticks([])
    for s in ax.spines.values(): s.set_lw(1); s.set_color("#222")


def _loc2(fig, P, ext):
    ax = fig.add_axes(LOC2); ax.set_facecolor("#cfe8f3")
    M = _locales()
    aqui = M[M.contains(P)]
    wmin, wmax = (60000, 400000) if PAIS == "COL" else (250000, 1200000)
    w = min(max(wmin, (ext[2] - ext[0]) * (1.4 if PAIS == "COL" else 4)), wmax); h = w * (LOC2[3] * FH) / (LOC2[2] * FW)
    vis = M[M.intersects(box(P.x - w / 2, P.y - h / 2, P.x + w / 2, P.y + h / 2))].copy()
    pal = ["#f3d1e3", "#d7d1f0", "#fde2b8", "#c9e4c5", "#f9f3b5", "#e6d3c3", "#c8e6f5"]
    vis["c"] = [pal[i % len(pal)] for i in range(len(vis))]
    vis.plot(ax=ax, color=vis.c, edgecolor="#8d8d8d", lw=.4)
    if len(aqui): aqui.plot(ax=ax, color="#ffb74d", edgecolor="#5d4037", lw=.6)
    ax.plot(P.x, P.y, "*", ms=9, mfc=C_PROY, mec="w", mew=.6, zorder=6)
    ax.add_patch(Rectangle((ext[0], ext[1]), ext[2] - ext[0], ext[3] - ext[1], fc="none", ec="#c62828", lw=1.1, zorder=6))
    if len(vis) <= 60:
        for r in vis.itertuples():
            q = r.geometry.representative_point()
            if abs(q.x - P.x) < w / 2 * .9 and abs(q.y - P.y) < h / 2 * .9:
                es = len(aqui) and r.nombre == aqui.nombre.iloc[0]
                ax.text(q.x, q.y, r.nombre, fontsize=4.6, ha="center", va="center", color="#263238",
                        fontweight="bold" if es else "normal", zorder=7)
    ax.set_xlim(P.x - w / 2, P.x + w / 2); ax.set_ylim(P.y - h / 2, P.y + h / 2); ax.set_xticks([]); ax.set_yticks([])
    for s in ax.spines.values(): s.set_lw(1); s.set_color("#222")


def _leyenda(ax, titulo, items, ncol=1, fs=7):
    ax.text(.5, .9, titulo, ha="center", va="center", fontsize=9, fontweight="bold")
    if items:
        ax.legend([h for h, _ in items], [t for _, t in items], loc="upper center", bbox_to_anchor=(.5, .8), frameon=False,
                  fontsize=fs, ncol=ncol, handlelength=2.2, columnspacing=1.0, labelspacing=.45, borderaxespad=0)


def _limpio(ax):
    ax.set_xlabel(""); ax.set_ylabel(""); ax.grid(False)


def plancha(dibujar, tematicas, salida, ext, lat, lon, titulo="", municipios=True, generales=()):
    ext = ajustar(ext); P = _xy(lat, lon)
    fig = plt.figure(figsize=(FW, FH)); fig.patch.set_facecolor("white")
    fig.add_artist(Rectangle((.012, .015), .976, .97, transform=fig.transFigure, fc="none", ec="#222", lw=1.6))
    fig.add_artist(Rectangle((.018, .021), .964, .958, transform=fig.transFigure, fc="none", ec="#222", lw=.6))
    ax = fig.add_axes(MAP)
    ax.imshow(satelite(ext), extent=(ext[0], ext[2], ext[1], ext[3]), zorder=0)
    if municipios:
        M = _locales(); M[M.intersects(box(*ext))].boundary.plot(ax=ax, color=C_MPIO, lw=.7, ls="--", zorder=2)
    dibujar(ax)
    ax.plot(P.x, P.y, "*", ms=15, mfc=C_PROY, mec="w", mew=.9, zorder=20)
    ax.set_xlim(ext[0], ext[2]); ax.set_ylim(ext[1], ext[3]); ax.set_aspect("equal")
    _coord(ax, ext); _norte(ax)
    for s in ax.spines.values(): s.set_lw(1); s.set_color("#222")
    _loc1(fig, lat, lon); _loc2(fig, P, ext)
    b1 = _caja(fig, B1)
    b1.text(.5, .7, "\n".join(textwrap.wrap(titulo.upper(), 40)), ha="center", va="center", fontsize=8.5, fontweight="bold", linespacing=1.35)
    _escala(b1, ext)
    for a in fig.axes: _limpio(a)
    _leyenda(_caja(fig, B2), "CONVENCIONES GENERALES", (_gen() if municipios else []) + list(generales))
    L = 34 if len(tematicas) <= 17 else 29
    items = [H_PROY] + [(h, t if len(t) <= L else t[:L - 1] + "…") for h, t in tematicas]; n = len(items)
    nc = 1 if n <= 6 else 2 if n <= 18 else 3; fs = 7 if n <= 10 else 6.0 if n <= 18 else 4.8
    _leyenda(_caja(fig, B3), "CONVENCIONES TEMÁTICAS", items, ncol=nc, fs=fs)
    fig.savefig(salida, dpi=200); plt.close(fig)


# ------------------------------------------------------------------ mapas del proyecto
def _malla(geo_em):
    import netCDF4 as nc
    d = nc.Dataset(geo_em)
    out = dict(lat=np.asarray(d["XLAT_M"][0]), lon=np.asarray(d["XLONG_M"][0]), dx=float(d.DX),
               lu=np.asarray(d["LU_INDEX"][0]).astype(int), clat=np.asarray(d["XLAT_C"][0]), clon=np.asarray(d["XLONG_C"][0]))
    d.close(); return out


def _celda(m, lat, lon):
    j, i = np.unravel_index(np.argmin((m["lat"] - lat) ** 2 + (m["lon"] - lon) ** 2), m["lat"].shape)
    return j, i


def _poligono_celda(m, j, i):
    from pyproj import Transformer
    t = Transformer.from_crs(4326, CRS, always_xy=True)
    xs, ys = t.transform([m["clon"][j, i], m["clon"][j, i + 1], m["clon"][j + 1, i + 1], m["clon"][j + 1, i]],
                         [m["clat"][j, i], m["clat"][j, i + 1], m["clat"][j + 1, i + 1], m["clat"][j + 1, i]])
    return list(zip(xs, ys))


def mapa_punto_wrf(p, geo_em_d02, salida):
    _usar(p)
    m = _malla(geo_em_d02); j, i = _celda(m, p.lat, p.lon)
    pc = _xy(m["lat"][j, i], m["lon"][j, i]); P = _xy(p.lat, p.lon)
    cel = _poligono_celda(m, j, i)
    e = (P.x - 7000, P.y - 7000, P.x + 7000, P.y + 7000)
    def d(ax):
        ax.add_patch(Polygon(cel, fc="none", ec="#ffd54f", lw=1.6, ls="--", zorder=8))
        ax.plot(pc.x, pc.y, "o", ms=8, mfc="#ffd54f", mec="k", zorder=9)
        ax.annotate(f"Centro de la celda WRF\n{m['lat'][j, i]:.3f}° N – {abs(m['lon'][j, i]):.3f}° W".replace(".", ","), (pc.x, pc.y),
                    xytext=(7, 7), textcoords="offset points", fontsize=7.5, color="w", fontweight="bold", zorder=9, path_effects=HALO)
    plancha(d, [(Line2D([], [], ls="", marker="o", ms=8, mfc="#ffd54f", mec="k"), f"Centro de la celda WRF (dominio de {m['dx'] / 1000:.0f} km)"),
                (Patch(fc="none", ec="#ffd54f", ls="--", lw=1.6), f"Celda WRF de {m['dx'] / 1000:.0f} km")],
            salida, e, p.lat, p.lon, titulo="Ubicación del punto de extracción del modelo WRF")


def mapa_dominios(p, geos, salida):
    _usar(p)
    from pyproj import Transformer
    t = Transformer.from_crs(4326, CRS, always_xy=True)
    marcos = []
    nombres = [f"d0{k + 1}" for k in range(len(geos))]
    for f in geos:
        m = _malla(f); cl, cn = m["clat"], m["clon"]
        borde_lon = np.r_[cn[0, :], cn[:, -1], cn[-1, ::-1], cn[::-1, 0]]
        borde_lat = np.r_[cl[0, :], cl[:, -1], cl[-1, ::-1], cl[::-1, 0]]
        marcos.append((list(zip(*t.transform(borde_lon, borde_lat))), m["dx"], m["lat"].shape))
    xs = [x for x, _ in marcos[0][0]]; ys = [y for _, y in marcos[0][0]]
    pad = (max(xs) - min(xs)) * .04
    e = (min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad)
    col = ["#ffd54f", "#00e5ff", "#ff6e40"]
    def d(ax):
        (_capa("departamentos.gpkg") if PAIS == "COL" else _capa("latam_estados.gpkg")).to_crs(CRS).boundary.plot(ax=ax, color=C_MPIO, lw=.6, alpha=.8, zorder=2)
        for (pol, dx, sh), c, n in zip(marcos, col, nombres):
            ax.add_patch(Polygon(pol, fc="none", ec=c, lw=2, zorder=8))
            x0 = min(x for x, _ in pol); y1 = max(y for _, y in pol)
            ax.text(x0, y1, f" {n} ", fontsize=9, color=c, fontweight="bold", va="top", ha="left", zorder=9, path_effects=HALO)
    tem = [(Patch(fc="none", ec=c, lw=2), f"Dominio {n}: {dx / 1000:.0f} km ({sh[1] + 1} × {sh[0] + 1} puntos de malla)")
           for (pol, dx, sh), c, n in zip(marcos, col, nombres)]
    plancha(d, tem, salida, e, p.lat, p.lon, titulo="Dominios de modelación del modelo WRF", municipios=False,
            generales=[(Line2D([], [], color="#8a8a8a", lw=1.2), "Límite departamental")])


CGLC_NOM = {1: "Bosque perennifolio de aguja", 2: "Bosque perennifolio de hoja ancha", 3: "Bosque caducifolio de aguja",
            4: "Bosque caducifolio de hoja ancha", 5: "Bosque mixto", 6: "Matorral cerrado", 7: "Matorral abierto",
            8: "Sabana arbolada", 9: "Sabana", 10: "Pastizal", 11: "Humedal permanente", 12: "Cultivos", 13: "Urbano",
            14: "Mosaico de cultivos y vegetación natural", 15: "Nieve y hielo", 16: "Suelo desnudo", 17: "Agua"}
CORINE_NOM = {"111": "Tejido urbano continuo", "112": "Tejido urbano discontinuo", "121": "Zonas industriales o comerciales",
              "122": "Red vial y terrenos asociados", "124": "Aeropuertos", "131": "Zonas de extracción minera", "211": "Otros cultivos transitorios",
              "221": "Cultivos permanentes herbáceos", "222": "Cultivos permanentes arbustivos", "223": "Cultivos permanentes arbóreos",
              "231": "Pastos limpios", "232": "Pastos arbolados", "233": "Pastos enmalezados", "241": "Mosaico de cultivos",
              "242": "Mosaico de pastos y cultivos", "243": "Mosaico de cultivos, pastos y espacios naturales",
              "244": "Mosaico de pastos con espacios naturales", "245": "Mosaico de cultivos con espacios naturales", "311": "Bosque denso",
              "312": "Bosque abierto", "313": "Bosque fragmentado", "314": "Bosque de galería y ripario", "315": "Plantación forestal",
              "321": "Herbazal", "322": "Arbustal", "323": "Vegetación secundaria o en transición", "331": "Zonas arenosas naturales",
              "332": "Afloramientos rocosos", "333": "Tierras desnudas y degradadas", "334": "Zonas quemadas", "411": "Zonas pantanosas",
              "413": "Vegetación acuática sobre cuerpos de agua", "511": "Ríos", "512": "Lagunas, lagos y ciénagas naturales",
              "514": "Cuerpos de agua artificiales"}
CGLC_COL = {1: "#1b5e20", 2: "#2e7d32", 3: "#558b2f", 4: "#43a047", 5: "#66bb6a", 6: "#8d6e63", 7: "#bcaaa4", 8: "#c0ca33",
            9: "#fff176", 10: "#dce775", 11: "#4db6ac", 12: "#ffb74d", 13: "#e53935", 14: "#ffcc80", 15: "#ffffff", 16: "#d7ccc8", 17: "#1e88e5"}
PAL = {"1": ["#e31a1c", "#fb6a4a", "#b2182b", "#d6604d", "#67001f"],
       "2": ["#fff7bc", "#fee391", "#fec44f", "#fdd49e", "#fdbb84", "#fc8d59", "#ec7014", "#e6ab02", "#d9d9a0", "#bdb76b"],
       "3": ["#1b7837", "#5aae61", "#a6dba0", "#2d6a4f", "#74c476", "#99d8c9", "#c7e9c0", "#d9f0d3", "#bcbddc", "#8c6d31"],
       "4": ["#9ecae1", "#6baed6"], "5": ["#2171b5", "#4292c6", "#08519c"]}


def _sectores(ax, P):
    ax.add_patch(Rectangle((P.x - 5000, P.y - 5000), 10000, 10000, fc="none", ec="#ffeb3b", lw=1.8, zorder=12))
    ax.add_patch(Circle((P.x, P.y), 1000, fc="none", ec="w", lw=1.4, zorder=12))
    for s in range(12):
        a = math.radians(30 * s)
        ax.plot([P.x, P.x + 1000 * math.sin(a)], [P.y, P.y + 1000 * math.cos(a)], color="w", lw=.7, zorder=12)
    for s in range(12):
        a = math.radians(30 * s + 15)
        ax.text(P.x + 1250 * math.sin(a), P.y + 1250 * math.cos(a), str(s + 1), fontsize=6, color="w", ha="center", va="center",
                fontweight="bold", zorder=13, path_effects=HALO)


def mapa_coberturas(p, geo_em_d02, salida):
    _usar(p)
    P = _xy(p.lat, p.lon); e = (P.x - 5600, P.y - 5600, P.x + 5600, P.y + 5600)
    tem = []
    if p.cobertura and Path(p.cobertura).exists():
        c = gpd.read_file(p.cobertura).to_crs(CRS).clip(box(*ajustar(e)))
        c["cl"] = c[p.campo_cobertura].astype(str).str.replace(".0", "", regex=False).str.strip().str[:3]
        cls = sorted(c.cl.unique()); col = {}; k = {}
        for cl in cls:
            g = cl[0] if cl[0] in PAL else "2"; i = k.get(g, 0); k[g] = i + 1; col[cl] = PAL[g][i % len(PAL[g])]
        def d(ax):
            for cl in cls: c[c.cl == cl].plot(ax=ax, color=col[cl], lw=.1, edgecolor="#555", alpha=.85, zorder=3)
            _sectores(ax, P)
        tem = [(Patch(fc=col[cl], ec="#777"), f"{cl} {CORINE_NOM.get(cl, '')}".strip()) for cl in cls]
        fuente = "Coberturas de la tierra del proyecto (CORINE Land Cover adaptada para Colombia)"
    else:
        m = _malla(geo_em_d02); j0, i0 = _celda(m, p.lat, p.lon)
        celdas = []
        for j in range(max(j0 - 2, 0), min(j0 + 3, m["lat"].shape[0])):
            for i in range(max(i0 - 2, 0), min(i0 + 3, m["lat"].shape[1])):
                celdas.append((_poligono_celda(m, j, i), int(m["lu"][j, i])))
        cats = sorted({c for _, c in celdas})
        col = {c: CGLC_COL.get(c, "#e31a1c") for c in cats}
        def d(ax):
            for pol, c in celdas: ax.add_patch(Polygon(pol, fc=col[c], ec="#333", lw=.5, alpha=.45, zorder=3))
            _sectores(ax, P)
        tem = [(Patch(fc=col[c], ec="#777", alpha=.45), CGLC_NOM.get(c, f"LCZ urbana {c}") if c < 51 else f"Zona climática local urbana ({c})") for c in cats]
        fuente = "Uso del suelo CGLC-MODIS-LCZ del modelo WRF"
    gen = [(Patch(fc="none", ec="#e6c200", lw=1.8), "Área de 10 × 10 km (albedo y Bowen)"),
           (Patch(fc="none", ec="#555", lw=1.4), "Radio de 1 km y 12 sectores (rugosidad)")]
    plancha(d, tem, salida, e, p.lat, p.lon, titulo="Coberturas de la tierra empleadas en los parámetros de superficie", generales=gen)
    return fuente


def mapa_estaciones(p, est, salida):
    _usar(p)
    P = _xy(p.lat, p.lon)
    pts = [(_xy(e["lat"], e["lon"]), e) for e in est]
    R = p.radio_km * 1000
    xs = [q.x for q, _ in pts] + [P.x - R, P.x + R]; ys = [q.y for q, _ in pts] + [P.y - R, P.y + R]
    pad = 3000; e_ = (min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad)
    def d(ax):
        ax.add_patch(Circle((P.x, P.y), R, fc="none", ec="#00e5ff", lw=1.4, ls="--", zorder=8))
        for q, e in pts:
            ax.plot(q.x, q.y, "s", ms=8, mfc="#26c6da", mec="k", zorder=10)
            ax.annotate(f"{e['nombre']}\n({e['dist_km']:.0f} km)".replace(".", ","), (q.x, q.y), xytext=(6, 5), textcoords="offset points",
                        fontsize=6.5, color="w", fontweight="bold", zorder=11, path_effects=HALO)
    from .validacion import fuente_txt
    ft = fuente_txt(est)
    plancha(d, [(Line2D([], [], ls="", marker="s", ms=8, mfc="#26c6da", mec="k"), f"Estación {ft} ({len(est)})"),
                (Patch(fc="none", ec="#00e5ff", ls="--", lw=1.4), f"Radio de búsqueda ({p.radio_km:.0f} km)")],
            salida, e_, p.lat, p.lon, titulo=f"Estaciones {ft} empleadas en la validación de la meteorología")
