"""Parámetros de superficie para AERMET (albedo, Bowen, z0) con el método de AERSURFACE (EPA v24142).

- Con capa de coberturas CORINE del proyecto (código N3, p. ej. 231): se usa en 1 km para z0 y en 10 x 10 km
  para albedo y Bowen, completando con el uso del suelo de WRF (CGLC-MODIS-LCZ) donde la capa no cubre.
- Sin capa: solo el uso del suelo de WRF (resolución de 6 km).
Método:
 - z0: media geométrica ponderada por el inverso de la distancia, celdas de 30 m, radio 1 km, 12 sectores de 30°.
 - Bowen: media geométrica ponderada por área en 10 x 10 km. Albedo: media aritmética ponderada por área.
 - Dos temporadas: vegetación latente (columna 1 de AERSURFACE, otoño tardío/invierno sin nieve) y vegetación activa
   (columna 4, pleno verano). Meses latentes (meses_latentes): en el trópico, los meses secos (< 60 mm según el WRF);
   fuera del trópico, los tres meses de invierno. El usuario puede fijarlos. En los archivos se conservan los nombres
   históricos: "seca" = latente y "lluviosa" = activa.
 - Coordenadas planas del proyecto: CTM12 en Colombia, UTM WGS84 en los demás países (parámetro epsg).
"""
import json, numpy as np, pandas as pd, geopandas as gpd, netCDF4 as nc
from shapely.geometry import box
from rasterio import features
from rasterio.transform import from_origin
from pyproj import Transformer

CRS = 9377   # por defecto; calcular() recibe el EPSG del proyecto
# --- Valores de AERSURFACE por clase NLCD92 (EPA-454/B-24-003, nov. 2024, Tablas 6-1, 6-2 y 6-3) ---
#  No aeropuerto, regiones no áridas, Bowen con humedad promedio.
#  Columnas de la guía: 1 otoño tardío/invierno sin nieve, 4 pleno verano, 5 otoño sin cosechar.
#  clase: {columna: (albedo, bowen, z0)}
T5 = {
 11: {1: (.10, .1, .001), 4: (.10, .1, .001), 5: (.10, .1, .001)},   # agua
 21: {1: (.18, 1.0, .30), 4: (.16, .8, .40),  5: (.16, 1.0, .40)},   # residencial baja densidad
 22: {1: (.18, 1.5, 1.0), 4: (.18, 1.5, 1.0), 5: (.18, 1.5, 1.0)},   # residencial alta densidad
 23: {1: (.18, 1.5, .70), 4: (.18, 1.5, .70), 5: (.18, 1.5, .70)},   # comercial/industrial/vías
 31: {1: (.20, 1.5, .05), 4: (.20, 1.5, .05), 5: (.20, 1.5, .05)},   # suelo desnudo/arena (no árido)
 32: {1: (.20, 1.5, .30), 4: (.20, 1.5, .30), 5: (.20, 1.5, .30)},   # canteras/minas
 33: {1: (.18, 1.0, .20), 4: (.18, 1.0, .20), 5: (.18, 1.0, .20)},   # transicional
 41: {1: (.17, 1.0, .60), 4: (.16, .3, 1.30), 5: (.16, 1.0, 1.30)},  # bosque caducifolio
 42: {1: (.12, .8, 1.30), 4: (.12, .3, 1.30), 5: (.12, .8, 1.30)},   # bosque perennifolio
 43: {1: (.14, .9, .90),  4: (.14, .3, 1.30), 5: (.14, .9, 1.30)},   # bosque mixto
 51: {1: (.18, 1.5, .30), 4: (.18, 1.0, .30), 5: (.18, 1.5, .30)},   # arbustal (no árido)
 61: {1: (.18, .7, .10),  4: (.18, .5, .30),  5: (.18, .7, .30)},    # huertos / cultivos permanentes
 71: {1: (.20, 1.0, .01), 4: (.18, .8, .10),  5: (.18, 1.0, .10)},   # herbazal / pastizal
 81: {1: (.18, .7, .02),  4: (.20, .5, .15),  5: (.20, .7, .15)},    # pastos
 82: {1: (.18, .7, .02),  4: (.20, .5, .20),  5: (.20, .7, .20)},    # cultivos
 91: {1: (.14, .3, .40),  4: (.14, .2, .50),  5: (.14, .2, .50)},    # humedal arbolado
 92: {1: (.14, .1, .20),  4: (.14, .1, .20),  5: (.14, .1, .20)},    # humedal herbáceo
}
COL_LLUVIOSA = 4                                   # pleno verano con vegetación exuberante
COL_SECA = 1                                       # vegetación latente en temporada seca
T = {c: v[COL_LLUVIOSA][:1] + v[COL_SECA][:1] + v[COL_LLUVIOSA][1:2] + v[COL_SECA][1:2]
        + v[COL_LLUVIOSA][2:] + v[COL_SECA][2:] for c, v in T5.items()}
# --- Equivalencia CORINE Colombia (N3 / NOMENCLAT) -> mezcla de clases AERSURFACE ---
CORINE = {
 '111': {22: 1}, '112': {21: 1}, '121': {23: 1}, '122': {23: 1}, '1221': {23: 1},
 '211': {82: 1}, '221': {82: 1}, '222': {61: 1}, '2221': {61: 1}, '223': {61: 1}, '2231': {61: 1},
 '231': {81: 1},                       # pastos limpios
 '232': {81: .7, 41: .3},              # pastos arbolados (30 % árboles)
 '233': {71: .7, 51: .3},              # pastos enmalezados
 '241': {82: 1}, '242': {81: .5, 82: .5},
 '243': {81: .4, 82: .3, 51: .3}, '244': {81: .6, 51: .4},
 '311': {41: 1}, '31121': {41: 1}, '313': {41: .7, 81: .3}, '3132': {41: .7, 81: .3}, '314': {41: 1},
 '321': {71: 1}, '322': {51: 1}, '3221': {51: 1},
 '323': {51: 1}, '3231': {41: .5, 51: .5}, '3232': {51: 1},
 '331': {31: 1}, '333': {31: 1}, '334': {33: 1},
 '411': {92: 1}, '413': {92: 1}, '512': {11: 1}, '514': {11: 1},
}
# --- Equivalencia CGLC-MODIS-LCZ (WRF) -> AERSURFACE (para el resto de 10 x 10 km) ---
CGLC = {1: {42: 1}, 2: {42: 1}, 3: {41: 1}, 4: {41: 1}, 5: {43: 1}, 6: {51: 1}, 7: {51: 1},
        8: {81: .7, 41: .3}, 9: {81: 1}, 10: {71: 1}, 11: {92: 1}, 12: {82: 1}, 13: {22: 1},
        14: {81: 1}, 15: {31: 1}, 16: {31: 1}, 17: {11: 1}}
for k in range(51, 62): CGLC[k] = {21: 1} if k in (56, 57, 58, 59, 60, 61) else {22: 1}


def props(mix, e):
    """Albedo (aritm.), Bowen y z0 (geom.) de una mezcla de clases, estación e (0/1)."""
    alb = sum(f * T[c][e] for c, f in mix.items())
    bow = np.exp(sum(f * np.log(T[c][2 + e]) for c, f in mix.items()))
    z0 = np.exp(sum(f * np.log(T[c][4 + e]) for c, f in mix.items()))
    return alb, bow, z0




def _mezclas(g, campo, crs=CRS):
    g = g.to_crs(crs).copy()
    g["cod"] = g[campo].astype(str).str.replace(".0", "", regex=False).str.strip()
    g["mix"] = [CORINE.get(c, CORINE.get(c[:3])) for c in g["cod"]]
    falt = sorted(set(g.loc[g["mix"].isna(), "cod"]))
    g = g[g["mix"].notna()]
    return g, falt


def _cglc_mezcla(geo_em, X0, Y0, media=5000, crs=CRS):
    d = nc.Dataset(geo_em); lat = d["XLAT_M"][0]; lon = d["XLONG_M"][0]; luf = d["LANDUSEF"][0]
    t = Transformer.from_crs(4326, crs, always_xy=True); x, y = t.transform(np.asarray(lon), np.asarray(lat))
    dx = float(d.DX) / 2; d.close()
    f = np.zeros(luf.shape[0]); W = 0
    for j in range(x.shape[0]):
        for i in range(x.shape[1]):
            ox = max(0, min(x[j, i] + dx, X0 + media) - max(x[j, i] - dx, X0 - media))
            oy = max(0, min(y[j, i] + dx, Y0 + media) - max(y[j, i] - dx, Y0 - media))
            if ox * oy > 0: f += ox * oy * np.asarray(luf[:, j, i]); W += ox * oy
    f /= W
    mix = {}
    for k, fk in enumerate(f, start=1):
        if fk < 1e-4: continue
        for c, fc in CGLC.get(k, {81: 1}).items(): mix[c] = mix.get(c, 0) + fk * fc
    s = sum(mix.values())
    return {c: v / s for c, v in mix.items()}, f


def meses_latentes(lat, lluvia_mensual=None, umbral_mm=60):
    """Meses de vegetación latente: secos (< 60 mm) en el trópico; invierno fuera de él."""
    if abs(lat) > 23.5:
        return [6, 7, 8] if lat < 0 else [12, 1, 2]
    if lluvia_mensual is None:
        return [12, 1, 2, 3]
    return [m for m in range(1, 13) if lluvia_mensual.get(m, 999) < umbral_mm]


def calcular(lat, lon, geo_em, salida, cobertura=None, campo=None, meses_secos=(12, 1, 2, 3), titulo="", epsg=CRS):
    X0, Y0 = Transformer.from_crs(4326, epsg, always_xy=True).transform(lon, lat)
    mix_cglc, f_cglc = _cglc_mezcla(geo_em, X0, Y0, crs=epsg)
    falt = []; cob1 = 0.0; cob10 = 0.0
    if cobertura:
        g, falt = _mezclas(gpd.read_file(cobertura), campo, epsg)
        g = g.clip(box(X0 - 5000, Y0 - 5000, X0 + 5000, Y0 + 5000))
    else:
        g = None
    # ---------- z0 en 1 km ----------
    res, R = 30.0, 1000.0; n = int(2 * R / res) + 1
    tr = from_origin(X0 - R - res / 2, Y0 + R + res / 2, res, res)
    jj, ii = np.mgrid[0:n, 0:n]
    dx = (X0 - R + ii * res) - X0; dy = (Y0 + R - jj * res) - Y0
    r = np.hypot(dx, dy); az = (np.degrees(np.arctan2(dx, dy)) + 360) % 360
    dentro = (r <= R) & (r > 0)
    z0_sec = {}
    for e in (0, 1):
        base = np.log(props(mix_cglc, e)[2])
        zz = np.full((n, n), base)
        if g is not None and len(g):
            vals = [(geom, np.log(props(m, e)[2])) for geom, m in zip(g.geometry, g["mix"])]
            ras = features.rasterize(vals, out_shape=(n, n), transform=tr, fill=np.nan, dtype="float64")
            cob1 = float(np.isfinite(ras[dentro]).mean()); zz = np.where(np.isfinite(ras), ras, base)
        z = []
        for s in range(12):
            m = dentro & (az >= 30 * s) & (az < 30 * (s + 1))
            w = 1.0 / np.maximum(r[m], res)
            z.append(float(np.exp((w * zz[m]).sum() / w.sum())))
        z0_sec[e] = z
    # ---------- albedo y Bowen en 10 x 10 km ----------
    a_tot = 1e8; mix_tot = {}
    if g is not None and len(g):
        g = g.assign(a=g.area); a_cor = float(g["a"].sum()); cob10 = a_cor / a_tot
        for m, a in zip(g["mix"], g["a"]):
            for c, fc in m.items(): mix_tot[c] = mix_tot.get(c, 0) + fc * a / a_tot
    else:
        a_cor = 0.0
    for c, fc in mix_cglc.items(): mix_tot[c] = mix_tot.get(c, 0) + fc * (a_tot - a_cor) / a_tot
    ab = {e: props(mix_tot, e)[:2] for e in (0, 1)}
    # ---------- salida ----------
    filas = []
    for mes in range(1, 13):
        e = 1 if mes in meses_secos else 0
        for s in range(12):
            filas.append(dict(mes=mes, sector=s + 1, ini=30 * s, fin=30 * (s + 1), temporada="seca" if e else "lluviosa",
                              albedo=round(ab[e][0], 3), bowen=round(ab[e][1], 3), z0=round(z0_sec[e][s], 4)))
    pd.DataFrame(filas).to_csv(f"{salida}/caracteristicas_superficie.csv", index=False)
    with open(f"{salida}/AERSFC.DAT", "w") as fh:
        fh.write(f"** Características de superficie - {titulo}\n")
        fh.write("** Método AERSURFACE (EPA v24142) " + ("con coberturas CORINE del proyecto + " if cobertura else "con ") + "CGLC-MODIS-LCZ (WRF)\n")
        fh.write("   FREQ_SECT  MONTHLY  12\n")
        for s in range(12): fh.write(f"   SECTOR    {s+1:2d}  {30*s:3d}  {30*(s+1):3d}\n")
        for f_ in filas: fh.write(f"   SITE_CHAR {f_['mes']:2d} {f_['sector']:2d}  {f_['albedo']:5.3f}  {f_['bowen']:5.3f}  {f_['z0']:6.4f}\n")
    res_ = dict(fuente="CORINE del proyecto + CGLC-MODIS-LCZ" if cobertura else "CGLC-MODIS-LCZ (WRF)",
                cobertura_1km=round(cob1, 3), cobertura_10km=round(cob10, 3), meses_secos=list(meses_secos),
                albedo={"lluviosa": round(ab[0][0], 3), "seca": round(ab[1][0], 3)},
                bowen={"lluviosa": round(ab[0][1], 3), "seca": round(ab[1][1], 3)},
                z0={"lluviosa": [round(v, 3) for v in z0_sec[0]], "seca": [round(v, 3) for v in z0_sec[1]]},
                codigos_sin_equivalencia=falt)
    json.dump(res_, open(f"{salida}/resumen_superficie.json", "w"), indent=1, ensure_ascii=False)
    return res_
