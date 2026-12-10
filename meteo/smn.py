"""Observaciones horarias del Servicio Meteorológico Nacional de Argentina (SMN), datos abiertos.

- Catálogo: https://ssl.smn.gob.ar/dpd/zipopendata.php?dato=estaciones  (ZIP con estaciones_smn.txt: nombre,
  provincia, latitud y longitud en grados y minutos, altura, número OMM y código OACI).
- Un archivo por día con todas las estaciones (~120):
  https://ssl.smn.gob.ar/dpd/descarga_opendata.php?file=observaciones/datohorario{AAAAMMDD}.txt
  Columnas de ancho fijo: FECHA (DDMMAAAA), HORA (hora oficial argentina, UTC-3), TEMP (°C), HUM (%),
  PNM (hPa), DD (dirección, grados), FF (km/h), NOMBRE. Hay archivos desde al menos 2018 (comprobado).
Los archivos diarios se guardan en caché y se comparten entre proyectos del mismo año.
"""
import io, math, re, unicodedata, zipfile, datetime as dt
import numpy as np, pandas as pd
from pathlib import Path

URL_EST = "https://ssl.smn.gob.ar/dpd/zipopendata.php?dato=estaciones"
URL_DIA = "https://ssl.smn.gob.ar/dpd/descarga_opendata.php?file=observaciones/datohorario{fecha}.txt"
HOA = -3                       # hora oficial argentina de los archivos
COLS = [(0, 8), (8, 14), (14, 20), (20, 25), (25, 33), (33, 38), (38, 43), (43, None)]
NOMBRES = ["fecha", "hora", "T", "HR", "PNM", "DV", "FF", "nombre"]
VARIABLES = ["temperatura", "humedad", "vel_viento", "dir_viento"]


def _norm(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().upper()
    return re.sub(r"\s+", " ", s).strip()


def _km(a, b, c, d):
    p1, p2 = math.radians(a), math.radians(c)
    x = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(d - b) / 2) ** 2
    return 12742 * math.asin(math.sqrt(x))


def catalogo(get, cache):
    f = Path(cache) / "smn_estaciones.txt"
    if not f.exists():
        b = get(URL_EST)
        txt = zipfile.ZipFile(io.BytesIO(b)).read("estaciones_smn.txt") if b[:2] == b"PK" else b
        f.parent.mkdir(parents=True, exist_ok=True); f.write_bytes(txt)
    out = []
    for l in f.read_bytes().decode("latin-1").splitlines()[2:]:
        m = re.search(r"(-?\d+)\s+(\d+)\s+(-?\d+)\s+(\d+)\s+(-?\d+)\s+(\d+)\s*(\S*)\s*$", l)
        if not m: continue
        g1, m1, g2, m2, alt, nro, oaci = m.groups()
        la = (abs(int(g1)) + int(m1) / 60) * (-1 if g1.startswith("-") else 1)
        lo = (abs(int(g2)) + int(m2) / 60) * (-1 if g2.startswith("-") else 1)
        out.append(dict(nombre=l[:31].strip(), lat=la, lon=lo, altitud=alt, nro=nro, oaci=oaci))
    return out


def estaciones(lat, lon, radio_km, get, cache, maximo=12):
    out = []
    for e in catalogo(get, cache):
        d = _km(lat, lon, e["lat"], e["lon"])
        if d <= radio_km:
            out.append(dict(codigo=e["nro"] or _norm(e["nombre"]), cod_original=e["nombre"], nombre=e["nombre"].title(),
                            lat=e["lat"], lon=e["lon"], altitud=e["altitud"], dist_km=round(d, 1), fuente="SMN",
                            variables=list(VARIABLES)))
    return sorted(out, key=lambda e: e["dist_km"])[:maximo]


def leer_dia(txt):
    lineas = [l for l in txt.splitlines()[2:] if l[:8].strip().isdigit()]
    if not lineas:
        return pd.DataFrame(columns=NOMBRES)
    d = pd.read_fwf(io.StringIO("\n".join(lineas)), colspecs=COLS, names=NOMBRES, dtype=str)
    for c in ("hora", "T", "HR", "PNM", "DV", "FF"):
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d["nombre"] = d.nombre.map(_norm)
    d["t_hoa"] = pd.to_datetime(d.fecha, format="%d%m%Y", errors="coerce") + pd.to_timedelta(d.hora, unit="h")
    return d


def anio(anio_, get, cache, avance=None):
    """Descarga (o lee de la caché) los archivos diarios del año; devuelve un solo DataFrame."""
    carpeta = Path(cache) / f"smn_{anio_}"; carpeta.mkdir(parents=True, exist_ok=True)
    partes = []
    dias = [dt.date(anio_, 1, 1) + dt.timedelta(days=k) for k in range(366)]
    dias = [x for x in dias if x.year == anio_] + [dt.date(anio_ + 1, 1, 1)]     # +1 día para completar la hora local
    for k, dia in enumerate(dias):
        f = carpeta / f"datohorario{dia:%Y%m%d}.txt"
        if not f.exists():
            try:
                b = get(URL_DIA.format(fecha=f"{dia:%Y%m%d}"))
                if b.lstrip().startswith(b"FECHA"): f.write_bytes(b)
            except Exception:
                continue
        if f.exists():
            partes.append(leer_dia(f.read_bytes().decode("latin-1")))
        if avance: avance((k + 1) / len(dias))
    return pd.concat(partes, ignore_index=True) if partes else pd.DataFrame(columns=NOMBRES + ["t_hoa"])


def serie(est, datos, anio_, utc):
    g = datos[datos.nombre == _norm(est["cod_original"])].copy()
    idx = pd.date_range(f"{anio_}-01-01", f"{anio_}-12-31 23:00", freq="1h")
    if g.empty:
        return pd.DataFrame(index=idx, columns=["T", "HR", "VV", "DV"], dtype=float)
    g.index = g.t_hoa + pd.Timedelta(hours=utc - HOA)
    g["VV"] = g.FF / 3.6
    g.loc[(g.HR < 1) | (g.HR > 100), "HR"] = np.nan
    g.loc[(g.DV <= 0) | (g.DV > 360) | (g.VV < 0.1), "DV"] = np.nan     # 0 = calma, 990 = variable
    h = g[["T", "HR", "VV", "DV"]].groupby(level=0).first()
    return h.reindex(idx)
