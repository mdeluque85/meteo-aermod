"""Observaciones horarias del INMET (Brasil): estaciones automáticas, archivos anuales abiertos.

Fuente: https://portal.inmet.gov.br/dadoshistoricos  ->  uploads/dadoshistoricos/{año}.zip, un CSV por estación.
Cada CSV (latin-1, separador ';', coma decimal) trae 8 líneas de metadatos (región, UF, estación, código WMO,
latitud, longitud, altitud, fecha de fundación) y luego una fila por hora. Faltante = -9999.
La hora viene en UTC ("Hora UTC" o "HORA (UTC)"); los encabezados cambiaron entre años, por eso las columnas se
buscan por palabras clave.
"""
import io, math, re, zipfile
import numpy as np, pandas as pd
from pathlib import Path

URL = "https://portal.inmet.gov.br/uploads/dadoshistoricos/{anio}.zip"
VARIABLES = ["temperatura", "humedad", "vel_viento", "dir_viento"]
CLAVES = {"T": ["BULBO SECO"], "HR": ["UMIDADE RELATIVA DO AR, HORARIA", "UMIDADE RELATIVA DO AR, HOR"],
          "VV": ["VENTO, VELOCIDADE"], "DV": ["VENTO, DIRE"]}


def _km(a, b, c, d):
    p1, p2 = math.radians(a), math.radians(c)
    x = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(d - b) / 2) ** 2
    return 12742 * math.asin(math.sqrt(x))


def _num(s):
    return float(str(s).strip().replace(",", ".")) if str(s).strip() not in ("", "-9999") else float("nan")


def zip_anual(anio, get, cache):
    f = Path(cache) / f"inmet_{anio}.zip"
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        b = get(URL.format(anio=anio))
        if not b.startswith(b"PK"):
            raise RuntimeError("El INMET no devolvió el archivo ZIP del año")
        tmp = f.with_suffix(".parcial"); tmp.write_bytes(b); tmp.replace(f)
    return f


def _meta(txt):
    m = {}
    for l in txt.splitlines()[:8]:
        if ":" in l:
            k, v = l.split(":", 1); m[k.strip().upper()] = v.strip().strip(";").strip()
    return m


def estaciones(lat, lon, anio, radio_km, zip_path, maximo=12):
    out = []
    with zipfile.ZipFile(zip_path) as z:
        for n in z.namelist():
            if not n.upper().endswith(".CSV"): continue
            with z.open(n) as fh:
                cab = fh.read(1500).decode("latin-1", "ignore")
            m = _meta(cab)
            try:
                la = _num(m.get("LATITUDE", "")); lo = _num(m.get("LONGITUDE", ""))
            except ValueError:
                continue
            if math.isnan(la) or math.isnan(lo): continue
            d = _km(lat, lon, la, lo)
            if d <= radio_km:
                cod = m.get("CODIGO (WMO)", m.get("CÓDIGO (WMO)", Path(n).stem))
                out.append(dict(codigo=cod, cod_original=n, nombre=m.get("ESTACAO", m.get("ESTAÇÃO", cod)).title(), lat=la, lon=lo,
                                altitud=m.get("ALTITUDE", ""), dist_km=round(d, 1), fuente="INMET", variables=list(VARIABLES)))
    out.sort(key=lambda e: e["dist_km"])
    return out[:maximo]


def leer(txt, utc, anio=None):
    """DataFrame horario en hora estándar local con T, HR, VV y DV a partir del texto de un CSV del INMET."""
    lineas = txt.splitlines()
    i = next(k for k, l in enumerate(lineas) if l.upper().startswith("DATA") and "HORA" in l.upper())
    d = pd.read_csv(io.StringIO("\n".join(lineas[i:])), sep=";", dtype=str)
    cols = list(d.columns)
    fecha = d[cols[0]].str.replace("/", "-").str.strip()
    hora = d[cols[1]].str.extract(r"(\d{1,2}):?(\d{2})")
    t = pd.to_datetime(fecha + " " + hora[0].str.zfill(2) + ":" + hora[1], errors="coerce")
    utc_archivo = any("UTC" in c.upper() for c in cols[:2])
    t = t + pd.Timedelta(hours=utc) if utc_archivo else t + pd.Timedelta(hours=utc + 3)   # sin UTC: hora de Brasilia (-3)
    f = pd.DataFrame(index=t)
    for k, claves in CLAVES.items():
        c = next((c for c in cols if any(x in c.upper() for x in claves)), None)
        f[k] = d[c].map(_num).values if c else np.nan
    f.loc[(f.HR < 1) | (f.HR > 100), "HR"] = np.nan
    f.loc[(f.VV < 0) | (f.VV > 60), "VV"] = np.nan
    f.loc[(f.DV < 0) | (f.DV > 360) | (f.VV < 0.1), "DV"] = np.nan          # calma: sin dirección
    f = f[f.index.notna()]
    return f.groupby(level=0).mean()


def serie(est, anio, utc, zip_path):
    with zipfile.ZipFile(zip_path) as z:
        txt = z.read(est["cod_original"]).decode("latin-1", "ignore")
    h = leer(txt, utc, anio)
    return h.reindex(pd.date_range(f"{anio}-01-01", f"{anio}-12-31 23:00", freq="1h"))
