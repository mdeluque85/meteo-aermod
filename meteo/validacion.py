"""Validación del WRF con estaciones meteorológicas cercanas al proyecto.

Fuentes: en Colombia, estaciones automáticas del IDEAM (datos.gov.co, descarga mes a mes); en los demás países, y en
Colombia si el IDEAM no tiene estaciones en el radio, NOAA GHCNh (Global Historical Climatology Network hourly, NCEI;
módulo ghcnh), que reemplazó a NOAA ISD y reúne los reportes horarios de aeropuertos y estaciones sinópticas.
Si el usuario carga un CSV propio (módulo propios), esas estaciones se suman a las oficiales.
1. Busca las estaciones con datos del año dentro del radio (temperatura, humedad, velocidad y dirección del viento).
2. Descarga las series y las lleva a valores horarios en hora estándar local.
3. Extrae el WRF (d02, o d03 si está activo) en la celda de cada estación y del proyecto.
4. Calcula sesgo, error absoluto, RMSE, IOA y r, y los compara con los criterios de desempeño
   para terreno simple y para terreno complejo o costero.
"""
import glob, json, math, time, urllib.parse, urllib.request
from pathlib import Path
import numpy as np, pandas as pd, netCDF4 as nc
from . import ghcnh, propios

DOM = "https://www.datos.gov.co"
DATASETS = {"temperatura": "sbwg-7ju4", "humedad": "uext-mhny", "vel_viento": "sgfv-3yp8", "dir_viento": "kiw7-v9ta"}
CRITERIOS = {   # variable: (simple, complejo)
    "T": (dict(sesgo=0.5, error=2.0, ioa=0.8), dict(sesgo=2.0, error=3.5)),
    "VV": (dict(sesgo=0.5, rmse=2.0, ioa=0.6), dict(sesgo=1.5, rmse=2.5)),
    "DV": (dict(sesgo=10, error=30), dict(sesgo=10, error=55)),
}
MAX_ESTACIONES = 12   # las más cercanas con datos (en ciudades hay decenas dentro del radio)
NOMBRES = {"T": "Temperatura 2 m (°C)", "HR": "Humedad relativa (%)", "VV": "Velocidad viento 10 m (m/s)", "DV": "Dirección viento (°)"}


def _get(url, intentos=4, timeout=180):
    for k in range(intentos):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "meteo-aermod/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception:
            time.sleep(5 * (k + 1))
    raise RuntimeError(f"No se pudo consultar {url}")


def _km(a, b, c, d):
    p1, p2 = math.radians(a), math.radians(c)
    x = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(d - b) / 2) ** 2
    return 12742 * math.asin(math.sqrt(x))


def _rango_mes(anio, m):
    """Mes local en UTC (datos.gov.co publica en UTC; Colombia es UTC-5)."""
    ini = f"{anio}-{m:02d}-01T05:00:00"
    fin = f"{anio}-{m + 1:02d}-01T05:00:00" if m < 12 else f"{anio + 1}-01-01T05:00:00"
    return ini, fin


def _sondear(p, e, log):
    """Variables con datos del año en una estación: pide un solo registro de un mes (enero y, si está vacío, julio).

    Las consultas de un mes responden en menos de un segundo, aun cuando la estación no tiene datos; las de todo el
    año (o los conteos) recorren millones de filas y en datos.gov.co pueden tardar minutos o vencerse."""
    for var, ds in DATASETS.items():
        for m in (1, 7):
            ini, fin = _rango_mes(p.anio, m)
            q = urllib.parse.urlencode({"$select": "fechaobservacion", "$limit": 1, "$where": f"codigoestacion = '{e['cod_original']}' AND "
                                        f"fechaobservacion >= '{ini}' AND fechaobservacion < '{fin}'"})
            try:
                if json.loads(_get(f"{DOM}/resource/{ds}.json?{q}", intentos=2, timeout=60)):
                    e["variables"].append(var); break
            except Exception as ex:
                with open(log, "a") as fh: fh.write(f"IDEAM {e['codigo']} {var}: {ex}\n")
    return e


def _conteos(p, codigos, ds):
    """Registros del año por estación en un dataset, con una sola consulta agrupada (unos segundos para cien estaciones)."""
    ini, fin = f"{p.anio}-01-01T05:00:00", f"{p.anio + 1}-01-01T05:00:00"
    out = {}
    for i in range(0, len(codigos), 150):
        lista = ",".join(f"'{c}'" for c in codigos[i:i + 150])
        q = urllib.parse.urlencode({"$select": "codigoestacion, count(*) AS n", "$group": "codigoestacion", "$limit": 5000,
                                    "$where": f"codigoestacion in ({lista}) AND fechaobservacion >= '{ini}' AND fechaobservacion < '{fin}'"})
        for r in json.loads(_get(f"{DOM}/resource/{ds}.json?{q}", intentos=3, timeout=180)):
            out[str(r["codigoestacion"])] = int(r["n"])
    return out


def estaciones(p, log, minimo=2000):
    """Estaciones automáticas del catálogo del IDEAM dentro del radio que tienen datos del año, por variable.

    Una consulta agrupada por variable cuenta los registros del año de todas las estaciones candidatas a la vez
    (en el radio suele haber decenas de estaciones del catálogo sin datos). Se exige un mínimo de registros
    (unos tres meses de datos horarios) y se toman las MAX_ESTACIONES más cercanas. Si la consulta agrupada
    falla, se sondea estación por estación (un mes de muestra, en paralelo)."""
    cat = json.loads(_get(f"{DOM}/resource/hp9r-jxuu.json?$limit=50000"))
    cand, vistos = [], set()
    for r in cat:
        try: la, lo = float(r["latitud"]), float(r["longitud"])
        except (KeyError, ValueError): continue
        d = _km(p.lat, p.lon, la, lo); cod = str(r.get("codigo", ""))
        if d <= p.radio_km and "auto" in str(r.get("tecnologia", "")).lower() and cod not in vistos:
            vistos.add(cod)
            cand.append(dict(codigo=cod.lstrip("0"), cod_original=cod, nombre=str(r.get("nombre", cod)).title(), lat=la, lon=lo,
                             altitud=r.get("altitud"), municipio=r.get("municipio"), dist_km=round(d, 1), variables=[]))
    cand.sort(key=lambda e: e["dist_km"])
    if not cand: return []
    try:
        cods = [e["cod_original"] for e in cand]
        for var, ds in DATASETS.items():
            n = _conteos(p, cods, ds)
            for e in cand:
                if n.get(e["cod_original"], 0) >= minimo: e["variables"].append(var)
        con = [e for e in cand if e["variables"]]
    except Exception as ex:
        _escribir(log, f"IDEAM: la consulta agrupada falló ({ex}); se sondea estación por estación")
        from concurrent.futures import ThreadPoolExecutor
        con = []
        with ThreadPoolExecutor(8) as pool:
            for i in range(0, len(cand), 16):
                con += [e for e in pool.map(lambda e: _sondear(p, e, log), cand[i:i + 16]) if e["variables"]]
                if len(con) >= MAX_ESTACIONES: break
    return sorted(con, key=lambda e: e["dist_km"])[:MAX_ESTACIONES]


def _mes(p, est, var, m, log):
    ini, fin = _rango_mes(p.anio, m)
    where = f"codigoestacion = '{est['cod_original']}' AND fechaobservacion >= '{ini}' AND fechaobservacion < '{fin}'"
    filas, off = [], 0
    while True:
        q = urllib.parse.urlencode({"$select": "fechaobservacion,valorobservado,codigosensor", "$where": where,
                                    "$order": "fechaobservacion", "$limit": 50000, "$offset": off})
        try:
            parte = json.loads(_get(f"{DOM}/resource/{DATASETS[var]}.json?{q}", intentos=3, timeout=90))
        except Exception as ex:
            if log:
                with open(log, "a") as fh: fh.write(f"IDEAM {est['codigo']} {var} mes {m}: {ex}\n")
            break
        filas += parte
        if len(parte) < 50000: break
        off += 50000
    return filas


def serie_horaria(p, est, var, log=None):
    """Serie horaria local del año, descargada mes a mes (consultas pequeñas que no se vencen), seis meses a la vez."""
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(6) as ex:
        filas = [r for parte in ex.map(lambda m: _mes(p, est, var, m, log), range(1, 13)) for r in parte]
    if not filas:
        return None
    d = pd.DataFrame(filas); d["t"] = pd.to_datetime(d.fechaobservacion); d["v"] = pd.to_numeric(d.valorobservado, errors="coerce")
    sen = d.codigosensor.value_counts().index[0]; d = d[d.codigosensor == sen].set_index("t").sort_index()
    h = d.v.resample("1h").first() if var == "dir_viento" else d.v.resample("1h").mean()
    # datos.gov.co publica las fechas del IDEAM en UTC (máxima temperatura a las 19 h): se llevan a hora local UTC-5
    h.index = h.index - pd.Timedelta(hours=5)
    return h.reindex(pd.date_range(f"{p.anio}-01-01", f"{p.anio}-12-31 23:00", freq="1h"))


def extraer_wrf(wrfout, puntos, utc=-5):
    """Series horarias del WRF en las celdas más cercanas, en hora estándar local (utc = desfase en horas)."""
    d = nc.Dataset(wrfout[0]); lat, lon = d["XLAT"][0], d["XLONG"][0]; d.close()
    celdas = {k: np.unravel_index(np.argmin((lat - la) ** 2 + (lon - lo) ** 2), lat.shape) for k, (la, lo) in puntos.items()}
    filas = []
    for f in wrfout:
        d = nc.Dataset(f)
        tiempos = pd.to_datetime(["".join(t.astype(str)).replace("_", " ") for t in d["Times"][:]]) + pd.Timedelta(hours=utc)
        v = {n: d[n][:] for n in ["T2", "Q2", "PSFC", "U10", "V10", "PBLH", "RAINC", "RAINNC", "SWDOWN"]}; d.close()
        for k, (j, i) in celdas.items():
            T = v["T2"][:, j, i]; q = v["Q2"][:, j, i]; pr = v["PSFC"][:, j, i]; u = v["U10"][:, j, i]; vv = v["V10"][:, j, i]
            es = 611.2 * np.exp(17.67 * (T - 273.15) / (T - 29.65)); e = q * pr / (0.622 + q)
            filas.append(pd.DataFrame(dict(punto=k, fecha=tiempos, T2=T - 273.15, RH2=np.minimum(100, 100 * e / es), PSFC=pr / 100,
                                           WS10=np.hypot(u, vv), WD10=(np.degrees(np.arctan2(-u, -vv)) + 360) % 360,
                                           PBLH=v["PBLH"][:, j, i], LLUVIA=v["RAINC"][:, j, i] + v["RAINNC"][:, j, i],
                                           SWDOWN=v["SWDOWN"][:, j, i])))
    w = pd.concat(filas).drop_duplicates(["punto", "fecha"]).sort_values(["punto", "fecha"])
    w["lluvia_h"] = w.groupby("punto").LLUVIA.diff().clip(lower=0).fillna(0)
    return w


def _ioa(o, m):
    ob = o.mean(); return 1 - ((m - o) ** 2).sum() / ((abs(m - ob) + abs(o - ob)) ** 2).sum()


def _cumple(v, st, c):
    ok = abs(st["sesgo"]) <= c["sesgo"]
    if "error" in c: ok &= st["error_abs"] <= c["error"]
    if "rmse" in c: ok &= st["rmse"] <= c["rmse"]
    if "ioa" in c and not np.isnan(st.get("ioa", np.nan)): ok &= st["ioa"] >= c["ioa"]
    return "Cumple" if ok else "No cumple"


def _escribir(log, txt):
    with open(log, "a") as fh: fh.write(txt + "\n")


def _oficiales(p, salida, log):
    """IDEAM en Colombia; NOAA GHCNh en los demás países y en Colombia si el IDEAM no tiene estaciones."""
    if p.pais == "COL":
        try:
            est = estaciones(p, log)
        except Exception as ex:
            est = []; _escribir(log, f"IDEAM: {ex}")
        for e in est: e["fuente"] = "IDEAM"
        if est: return est
        _escribir(log, "Sin estaciones del IDEAM: se usan las de NOAA GHCNh")
    try:
        est = ghcnh.estaciones(p.lat, p.lon, p.anio, p.radio_km, lambda u: _get(u, intentos=3, timeout=300),
                               cache=DATOS_CACHE() / "ghcnh", maximo=MAX_ESTACIONES)
        if not est: _escribir(log, f"Sin estaciones de NOAA GHCNh con datos de {p.anio} a menos de {p.radio_km:.0f} km")
        return est
    except Exception as ex:
        _escribir(log, f"NOAA GHCNh: {ex}"); return []


def DATOS_CACHE():
    from .config import DATOS
    return Path(DATOS) / "observaciones"


def buscar_estaciones(p, salida, log):
    est = []
    if p.obs_propias:
        try:
            est = propios.estaciones(p.obs_propias, p.lat, p.lon)
        except Exception as ex:
            _escribir(log, f"Datos propios: {ex}")
    return est + _oficiales(p, salida, log)


def fuente_txt(est):
    """'del IDEAM', 'de NOAA GHCNh', 'del usuario' o combinaciones como 'del IDEAM y del usuario'."""
    f = sorted({e.get("fuente", "IDEAM") for e in est})
    art = {"IDEAM": "del IDEAM", "NOAA ISD": "de NOAA ISD", "NOAA GHCNh": "de NOAA GHCNh", "INMET": "del INMET", "DMC": "de la DMC", "SMN": "del SMN", "datos del usuario": "del usuario"}
    return " y ".join(art.get(x, f"de {x}") for x in f) or "de NOAA GHCNh"


CLASES_VV = [(0, 1, "< 1"), (1, 2, "1–2"), (2, 3, "2–3"), (3, 4, "3–4"), (4, 6, "4–6"), (6, 99, "> 6")]
LU_NOM = {1: "Bosque perennifolio de aguja", 2: "Bosque perennifolio de hoja ancha", 3: "Bosque caducifolio de aguja",
          4: "Bosque caducifolio de hoja ancha", 5: "Bosque mixto", 6: "Matorral cerrado", 7: "Matorral abierto", 8: "Sabana arbolada",
          9: "Sabana", 10: "Pastizal", 11: "Humedal permanente", 12: "Cultivos", 13: "Urbano", 14: "Mosaico de cultivos y vegetación",
          15: "Nieve y hielo", 16: "Suelo desnudo", 17: "Agua"}


def _z0_tabla(tbl="/opt/meteo/WRF/run/LANDUSE.TBL", tabla="MODIFIED_IGBP_MODIS_NOAH"):
    """Rugosidad (m) por categoría de uso del suelo según LANDUSE.TBL de WRF (estación de verano), si no está ZNT en el wrfout."""
    try:
        L = Path(tbl).read_text(errors="ignore").splitlines()
        k = next(i for i, l in enumerate(L) if l.strip() == tabla)
        n = int(L[k + 1].split(",")[0]); k = next(i for i in range(k, k + 5) if L[i].strip().upper() == "SUMMER")
        z = {}
        for l in L[k + 1:k + 1 + n]:
            v = [x.strip() for x in l.split(",")]
            z[int(v[0])] = float(v[4]) / 100
        return z
    except Exception:
        return {}


def celdas_estaciones(wrfout, est):
    """Celda del modelo de cada estación: distancia al centro, altura del modelo, uso del suelo y rugosidad media
    (ZNT del wrfout o, si no se guardó, la de LANDUSE.TBL para esa categoría; las zonas climáticas locales usan la urbana)."""
    d = nc.Dataset(wrfout[0]); lat, lon = np.asarray(d["XLAT"][0]), np.asarray(d["XLONG"][0])
    hgt = np.asarray(d["HGT"][0]); lu = np.asarray(d["LU_INDEX"][0]).astype(int)
    znt = np.asarray(d["ZNT"][:]).mean(axis=0) if "ZNT" in d.variables else None
    z0t = {} if znt is not None else _z0_tabla()
    dx = float(d.DX) / 1000; d.close()
    filas = []
    for e in est:
        j, i = np.unravel_index(np.argmin((lat - e["lat"]) ** 2 + (lon - e["lon"]) ** 2), lat.shape)
        try: alt = float(e.get("altitud"))
        except (TypeError, ValueError): alt = np.nan
        c = int(lu[j, i])
        filas.append(dict(estacion=e["codigo"], nombre=e["nombre"], resolucion_km=dx,
                          dist_celda_km=round(_km(e["lat"], e["lon"], float(lat[j, i]), float(lon[j, i])), 2),
                          altitud_estacion_m=alt, altura_celda_m=round(float(hgt[j, i]), 0),
                          dif_altura_m=round(float(hgt[j, i]) - alt, 0) if not np.isnan(alt) else np.nan,
                          uso_suelo_cat=c, uso_suelo=LU_NOM.get(c, f"Zona climática local {c - 50}" if c > 50 else str(c)),
                          rugosidad_z0_m=round(float(znt[j, i]), 3) if znt is not None else z0t.get(13 if c > 50 else c, np.nan),
                          fuente_z0="ZNT del wrfout" if znt is not None else "LANDUSE.TBL (verano)"))
    return pd.DataFrame(filas)


def diagnostico_viento(pares):
    """pares: {estacion: DataFrame con o (observada) y m (modelada) de velocidad, índice horario local}.
    Devuelve sesgo por clase de viento observado, día/noche (día 06:00-17:59) y ciclo diurno medio."""
    clases, dn, ciclo = [], [], []
    for cod, j in pares.items():
        for a, b, n in CLASES_VV:
            x = j[(j.o >= a) & (j.o < b)]
            clases.append(dict(estacion=cod, clase_obs_ms=n, n=len(x), obs=round(x.o.mean(), 2) if len(x) else np.nan,
                               mod=round(x.m.mean(), 2) if len(x) else np.nan, sesgo=round((x.m - x.o).mean(), 2) if len(x) else np.nan))
        h = j.index.hour
        for n, msk in [("Día (06-18 h)", (h >= 6) & (h < 18)), ("Noche (18-06 h)", (h < 6) | (h >= 18))]:
            x = j[msk]
            dn.append(dict(estacion=cod, periodo=n, n=len(x), obs=round(x.o.mean(), 2), mod=round(x.m.mean(), 2),
                           sesgo=round((x.m - x.o).mean(), 2), rmse=round(np.sqrt(((x.m - x.o) ** 2).mean()), 2)))
        g = j.groupby(h)
        ciclo.append(pd.DataFrame(dict(estacion=cod, hora=g.o.mean().index, obs=g.o.mean().round(2).values,
                                       mod=g.m.mean().round(2).values, sesgo=(g.m.mean() - g.o.mean()).round(2).values)))
    todas = pd.concat(pares.values()) if pares else pd.DataFrame(columns=["o", "m"])
    for a, b, n in CLASES_VV:
        x = todas[(todas.o >= a) & (todas.o < b)]
        clases.append(dict(estacion="TODAS", clase_obs_ms=n, n=len(x), obs=round(x.o.mean(), 2) if len(x) else np.nan,
                           mod=round(x.m.mean(), 2) if len(x) else np.nan, sesgo=round((x.m - x.o).mean(), 2) if len(x) else np.nan))
    return pd.DataFrame(clases), pd.DataFrame(dn), (pd.concat(ciclo) if ciclo else pd.DataFrame())


def validar(p, wrfout, salida, log, avance=lambda *a: None):
    est = buscar_estaciones(p, salida, log)
    puntos = {"PROYECTO": (p.lat, p.lon)} | {e["codigo"]: (e["lat"], e["lon"]) for e in est}
    avance(0.2, f"{len(est)} estaciones {fuente_txt(est)} en {p.radio_km:.0f} km")
    W = extraer_wrf(wrfout, puntos, p.utc); W.to_csv(f"{salida}/serie_horaria_WRF.csv", index=False)
    avance(0.5, "Series del WRF extraídas")
    mapa = {"temperatura": ("T", "T2"), "humedad": ("HR", "RH2"), "vel_viento": ("VV", "WS10"), "dir_viento": ("DV", "WD10")}
    COL_OBS = {"temperatura": "T", "humedad": "HR", "vel_viento": "VV", "dir_viento": "DV"}
    obs, filas, pares_vv = {}, [], {}
    for k, e in enumerate(est):
        if e.get("fuente", "IDEAM") == "IDEAM":
            for var in e["variables"]:
                try:
                    s = serie_horaria(p, e, var, log)
                except Exception as ex:
                    _escribir(log, f"IDEAM {e['codigo']} {var}: {ex}"); continue
                if s is not None: obs[(e["codigo"], var)] = s
            avance(0.5 + 0.4 * (k + 1) / max(len(est), 1), f"Estación {e['nombre']}")
            continue
        try:
            if e.get("fuente") == "datos del usuario":
                H = propios.serie(p.obs_propias, e, p.anio, p.utc, p.obs_hora)
            else:
                H = ghcnh.serie(e, p.anio, p.utc, lambda u: _get(u, intentos=3, timeout=300), DATOS_CACHE() / "ghcnh")
            for var, c in COL_OBS.items():
                if H[c].notna().sum(): obs[(e["codigo"], var)] = H[c]
        except Exception as ex:
            _escribir(log, f"{e.get('fuente', '')} {e['codigo']}: {ex}")
        avance(0.5 + 0.4 * (k + 1) / max(len(est), 1), f"Estación {e['nombre']}")
    for e in est:
        w = W[W.punto == e["codigo"]].set_index("fecha")
        for var, (cod, col) in mapa.items():
            if (e["codigo"], var) not in obs: continue
            j = pd.concat([obs[(e["codigo"], var)].rename("o"), w[col].rename("m")], axis=1).dropna()
            if cod == "DV" and (e["codigo"], "vel_viento") in obs:
                j = j.join(pd.concat([obs[(e["codigo"], "vel_viento")].rename("wso"), w.WS10.rename("wsm")], axis=1))
                j = j[(j.wso >= 0.5) & (j.wsm >= 0.5)]
            if len(j) < 500: continue
            if cod == "DV":
                dd = ((j.m - j.o + 180) % 360) - 180
                st = dict(n=len(j), obs=np.nan, mod=np.nan, sesgo=round(dd.mean(), 1), error_abs=round(dd.abs().mean(), 1),
                          rmse=np.nan, ioa=np.nan, r=np.nan)
            else:
                dd = j.m - j.o
                st = dict(n=len(j), obs=round(j.o.mean(), 2), mod=round(j.m.mean(), 2), sesgo=round(dd.mean(), 2),
                          error_abs=round(dd.abs().mean(), 2), rmse=round(np.sqrt((dd ** 2).mean()), 2),
                          ioa=round(_ioa(j.o, j.m), 2), r=round(j.o.corr(j.m), 2))
            crit = CRITERIOS.get(cod)
            filas.append(dict(estacion=e["codigo"], nombre=e["nombre"], dist_km=e["dist_km"], variable=NOMBRES[cod], **st,
                              terreno_simple=_cumple(cod, st, crit[0]) if crit else "—",
                              terreno_complejo=_cumple(cod, st, crit[1]) if crit else "—"))
            j.to_csv(f"{salida}/pares_{e['codigo']}_{cod}.csv")
            if cod == "VV": pares_vv[e["codigo"]] = j[["o", "m"]]
    R = pd.DataFrame(filas)
    try:
        CE = celdas_estaciones(wrfout, est); CL, DN, CI = diagnostico_viento(pares_vv)
    except Exception as ex:
        _escribir(log, f"Diagnóstico del viento: {ex}"); CE = CL = DN = CI = pd.DataFrame()
    crit = pd.DataFrame([["Temperatura", "|sesgo| ≤ 0,5 °C; error abs ≤ 2 °C; IOA ≥ 0,8", "|sesgo| ≤ 2 °C; error abs ≤ 3,5 °C"],
                         ["Velocidad del viento", "|sesgo| ≤ 0,5 m/s; RMSE ≤ 2 m/s; IOA ≥ 0,6", "|sesgo| ≤ 1,5 m/s; RMSE ≤ 2,5 m/s"],
                         ["Dirección del viento", "|sesgo| ≤ 10°; error abs ≤ 30°", "|sesgo| ≤ 10°; error abs ≤ 55°"]],
                        columns=["Variable", "Terreno simple", "Terreno complejo o costero"])
    for f in glob.glob(f"{salida}/Validacion_WRF_*.xlsx"): Path(f).unlink()
    with pd.ExcelWriter(f"{salida}/{nombre_excel(p, est)}") as xw:
        (R if len(R) else pd.DataFrame(dict(nota=["Sin estaciones con datos suficientes en el radio"]))).to_excel(xw, "Estadisticos", index=False)
        crit.to_excel(xw, "Criterios", index=False)
        pd.DataFrame(est).to_excel(xw, "Estaciones", index=False)
        for df, hoja in [(CE, "Celda_modelo"), (CL, "Sesgo_por_clase_viento"), (DN, "Sesgo_dia_noche"), (CI, "Ciclo_diurno_viento")]:
            if len(df): df.to_excel(xw, hoja, index=False)
    json.dump(est, open(f"{salida}/estaciones_validacion.json", "w"), indent=1, ensure_ascii=False)
    avance(1.0, f"{len(R)} comparaciones")
    return R, est, W


def nombre_excel(p, est):
    f = {e.get("fuente", "IDEAM") for e in est}
    tag = {frozenset({"IDEAM"}): "IDEAM", frozenset({"NOAA GHCNh"}): "GHCNh", frozenset({"NOAA ISD"}): "ISD", frozenset({"INMET"}): "INMET", frozenset({"DMC"}): "DMC", frozenset({"SMN"}): "SMN"}.get(frozenset(f), "estaciones")
    return f"Validacion_WRF_{tag}_{p.anio}.xlsx"


def leer_estaciones(vd):
    """Estaciones usadas en una validación (acepta el nombre antiguo de proyectos anteriores)."""
    for n in ("estaciones_validacion.json", "estaciones_ideam.json"):
        f = Path(vd) / n
        if f.exists():
            est = json.load(open(f))
            for e in est: e.setdefault("fuente", "IDEAM")
            return est
    return []


def archivo_excel(vd):
    f = sorted(glob.glob(f"{vd}/Validacion_WRF_*.xlsx"))
    return Path(f[0]) if f else None
