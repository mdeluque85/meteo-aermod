"""Observaciones horarias de NOAA ISD (Integrated Surface Database, NCEI) para validar el WRF en cualquier país.

ISD reúne los reportes METAR y SYNOP de más de 20.000 estaciones (sobre todo aeropuertos). Se usa:
  - la lista de estaciones isd-history.csv (coordenadas y periodo con datos), y
  - un archivo CSV por estación y año en /data/global-hourly/access/{año}/{USAF}{WBAN}.csv (horas en UTC).
Formatos (ISD Format Document): WND = "ddd,q,t,ssss,q" (dirección °, velocidad m/s x10, 999/9999 faltante,
tipo C = calma); TMP y DEW = "+tttt,q" (°C x10, +9999 faltante). Se descartan los datos con calidad 2, 3, 6 o 7
(sospechosos o erróneos) y los reportes especiales (FM-16) y resúmenes diarios o mensuales.
"""
import io, math, numpy as np, pandas as pd
from pathlib import Path

URL_LISTA = "https://www.ncei.noaa.gov/pub/data/noaa/isd-history.csv"
URL_DATOS = ["https://www.ncei.noaa.gov/data/global-hourly/access/{anio}/{id}.csv",       # NCEI
             "https://noaa-global-hourly-pds.s3.amazonaws.com/{anio}/{id}.csv"]          # copia en AWS Open Data
MALA_CALIDAD = set("2367")
TIPOS = {"FM-15", "FM-12", "FM-14", "AUTO", "SAO", "SY-MT", "SY-SA", "SY-AU", "SAOSP"}
VARIABLES = ["temperatura", "humedad", "vel_viento", "dir_viento"]


def _km(a, b, c, d):
    p1, p2 = math.radians(a), math.radians(c)
    x = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(d - b) / 2) ** 2
    return 12742 * math.asin(math.sqrt(x))


def estaciones(lat, lon, anio, radio_km, get, cache=None, maximo=12):
    """Estaciones ISD con periodo que cubre el año, dentro del radio, de la más cercana a la más lejana."""
    f = Path(cache) / "isd-history.csv" if cache else None
    txt = f.read_bytes() if f and f.exists() else get(URL_LISTA)
    if f and not f.exists(): f.parent.mkdir(parents=True, exist_ok=True); f.write_bytes(txt)
    h = pd.read_csv(io.BytesIO(txt), dtype=str).rename(columns={"STATION NAME": "NAME", "ELEV(M)": "ELEV"})
    h = h.dropna(subset=["LAT", "LON"])
    h["lat"] = pd.to_numeric(h.LAT, errors="coerce"); h["lon"] = pd.to_numeric(h.LON, errors="coerce")
    h = h[(h.lat.abs() > 0.01) | (h.lon.abs() > 0.01)]
    h = h[(h.BEGIN <= f"{anio}1231") & (h.END >= f"{anio}0101") & ~((h.USAF == "999999") & (h.WBAN == "99999"))]
    cerca = h[(h.lat - lat).abs() < radio_km / 100 + 0.5]
    out = []
    for r in cerca.itertuples():
        d = _km(lat, lon, r.lat, r.lon)
        if d <= radio_km:
            out.append(dict(codigo=f"{r.USAF}-{r.WBAN}", cod_original=f"{r.USAF}{r.WBAN}", nombre=str(r.NAME).title(),
                            lat=r.lat, lon=r.lon, altitud=r.ELEV, dist_km=round(d, 1), icao=r.ICAO if isinstance(r.ICAO, str) else "",
                            fuente="NOAA ISD", variables=list(VARIABLES)))
    out.sort(key=lambda e: e["dist_km"])
    vistos, uno = set(), []
    for e in out:                       # una misma estación puede figurar dos veces (cambio de código)
        k = (round(e["lat"], 2), round(e["lon"], 2))
        if k not in vistos: vistos.add(k); uno.append(e)
    return uno[:maximo]


def _campo(s, i, esc=1.0, falt=None):
    p = s.str.split(",", expand=True)
    v = pd.to_numeric(p[i], errors="coerce")
    q = p[i + 1] if i + 1 in p.columns else None
    if falt is not None: v = v.where(~v.isin(falt))
    if q is not None: v = v.where(~q.isin(MALA_CALIDAD))
    return v / esc


def leer(csv_bytes, utc):
    """DataFrame horario en hora estándar local con T (°C), HR (%), VV (m/s) y DV (°)."""
    d = pd.read_csv(io.BytesIO(csv_bytes), dtype=str, usecols=lambda c: c in {"DATE", "REPORT_TYPE", "WND", "TMP", "DEW"})
    if "REPORT_TYPE" in d: d = d[d.REPORT_TYPE.str.strip().isin(TIPOS) | d.REPORT_TYPE.isna()]
    t = pd.to_datetime(d.DATE, errors="coerce") + pd.Timedelta(hours=utc)
    T = _campo(d.TMP, 0, 10, [9999]); Td = _campo(d.DEW, 0, 10, [9999])
    w = d.WND.str.split(",", expand=True)
    dv = pd.to_numeric(w[0], errors="coerce"); vv = pd.to_numeric(w[3], errors="coerce") / 10
    ok_d = ~w[1].isin(MALA_CALIDAD); ok_v = ~w[4].isin(MALA_CALIDAD); calma = w[2] == "C"
    vv = vv.where(ok_v & (vv < 999.8)); vv = vv.mask(calma, 0.0)
    dv = dv.where(ok_d & (dv <= 360) & (dv > 0) & ~calma)
    es = lambda x: 6.112 * np.exp(17.62 * x / (243.12 + x))
    hr = (100 * es(Td) / es(T)).clip(upper=100)
    f = pd.DataFrame(dict(T=T.values, HR=hr.values, VV=vv.values, DV=dv.values), index=t.dt.round("h").values).sort_index()
    f = f[f.index.notna()]
    g = f.groupby(level=0)
    return pd.concat([g[["T", "HR", "VV"]].mean(), g["DV"].first()], axis=1)


def serie(est, anio, utc, get, cache):
    """Las cuatro series horarias (DataFrame) de una estación para el año, con caché en disco."""
    f = Path(cache) / f"{est['cod_original']}_{anio}.csv"
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True); ultimo = None
        for u in URL_DATOS:                     # NCEI a veces responde con una página HTML (migración a la nube)
            try:
                b = get(u.format(anio=anio, id=est["cod_original"]))
            except Exception as ex:
                ultimo = ex; continue
            if b[:40].lstrip().startswith(b'"STATION"') or b[:20].startswith(b"STATION"):
                f.write_bytes(b); break
            ultimo = RuntimeError(f"{u.split('/')[2]} no devolvió un CSV de ISD")
        else:
            raise ultimo or RuntimeError("Sin datos ISD")
    h = leer(f.read_bytes(), utc)
    idx = pd.date_range(f"{anio}-01-01", f"{anio}-12-31 23:00", freq="1h")
    return h.reindex(idx)
