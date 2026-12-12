"""Datos geográficos, dominios, descarga de ERA5 y corridas de WRF (WPS + real + wrf)."""
import calendar, datetime as dt, glob, json, os, re, shutil, subprocess, tarfile, time, urllib.request
from pathlib import Path
from .config import DATOS, WPS_DIR, WRF_DIR, PLANTILLAS, CDSAPI_RC

GEOG = DATOS / "WPS_GEOG"
URL_GEOG = "https://www2.mmm.ucar.edu/wrf/src/wps_files/geog_high_res_mandatory.tar.gz"
URL_CGLC = "https://www2.mmm.ucar.edu/wrf/src/wps_files/cglc_modis_lcz_global.tar.gz"


def correr(cmd, cwd, log, env=None):
    with open(log, "a") as fh:
        fh.write(f"\n$ {cmd}\n"); fh.flush()
        r = subprocess.run(cmd, cwd=cwd, shell=True, stdout=fh, stderr=subprocess.STDOUT,
                           env={**os.environ, **(env or {})})
    return r.returncode


def espacio(carpeta, gb, para):
    """Verifica el espacio libre del disco donde está la carpeta de la app."""
    libre = shutil.disk_usage(carpeta).free / 1e9
    if libre < gb:
        raise RuntimeError(f"Espacio insuficiente en el disco de la carpeta meteo-aermod: hay {libre:.0f} GB libres y se necesitan "
                           f"al menos {gb} GB para {para}. Libere espacio o mueva la carpeta meteo-aermod a un disco con más espacio "
                           f"(se recomiendan 120 GB libres) y dele Reintentar.")


# ------------------------------------------------------------------ datos geográficos
def preparar_geog(log, avance):
    """Descarga una sola vez los datos geográficos obligatorios (~2,6 GB) y CGLC-MODIS-LCZ."""
    if (GEOG / ".listo").exists():
        return
    GEOG.mkdir(parents=True, exist_ok=True)
    espacio(DATOS, 45, "los datos geográficos de WRF (unos 35 GB descomprimidos)")
    for k, url in enumerate([URL_GEOG, URL_CGLC]):
        dest = DATOS / Path(url).name
        if not dest.exists():
            def gancho(b, bs, total, k=k):
                if total > 0: avance(0.5 * k + 0.45 * min(1, b * bs / total))
            urllib.request.urlretrieve(url, dest.with_suffix(".parcial"), reporthook=gancho)
            dest.with_suffix(".parcial").rename(dest)
        with tarfile.open(dest) as t:
            t.extractall(GEOG if k == 1 else DATOS)
        dest.unlink()
    # el tar obligatorio trae la carpeta WPS_GEOG; el de CGLC se extrae dentro de ella
    (GEOG / ".listo").write_text("ok"); avance(1.0)


# ------------------------------------------------------------------ dominios
def proyeccion(lat):
    """Mercator cerca del ecuador; Lambert conforme en latitudes medias (sur de Sudamérica, norte de México)."""
    return "mercator" if abs(lat) <= 20 else "lambert"


# ------------------------------------------------------------------ d03 (2 km, opcional)
E_D02, MARGEN_D03 = 55, 5          # puntos de d02 por lado y celdas mínimas entre el borde de d03 y el de d02


def n_dominios(p):
    return 3 if getattr(p, "d03", False) else 2


def dominio_salida(p):
    """Dominio que leen MMIF, la validación y la superficie: d03 si está activo, si no d02."""
    return f"d0{n_dominios(p)}"


def revisar_d03(n):
    """Mensaje de error si el tamaño de d03 no es válido (None si está bien)."""
    if n < 13: return "d03 debe tener al menos 13 puntos por lado"
    if (n - 1) % 3: return f"(e_we − 1) y (e_sn − 1) deben ser múltiplos de 3; con {n} puntos queda {n - 1}"
    if (n - 1) // 3 > (E_D02 - 1) - 2 * MARGEN_D03:
        return f"d03 de {n} puntos ({(n - 1) * 2} km) no cabe en d02 dejando {MARGEN_D03} celdas de margen: máximo {3 * (E_D02 - 1 - 2 * MARGEN_D03) + 1} puntos"
    return None


def inicio_d03(n):
    """i_parent_start = j_parent_start de d03 en d02 para centrarlo en el proyecto (centro de d02 = punto 28)."""
    return (E_D02 + 1) // 2 - ((n - 1) // 3) // 2


def topo_por_dominio(p):
    nd = n_dominios(p)
    t = list(p.topo_wind_dom or [])[:nd] or [int(p.topo_wind)] * nd
    t += [t[-1]] * (nd - len(t))
    return [int(x) if p.pbl != "mynn" else 0 for x in t]     # topo_wind solo funciona con YSU


def _columna_d03(texto, valores, excluir=("fg_name",)):
    """Agrega la columna de d03 a cada línea de la forma 'clave = v1, v2,': el valor de 'valores' o el mismo de d02."""
    out = []
    for l in texto.splitlines():
        m = re.match(r"^(\s*)(\w+)(\s*=\s*)(.*?)(\s*!.*)?$", l)
        if m and m.group(2) not in excluir:
            partes = [x.strip() for x in m.group(4).rstrip().rstrip(",").split(",")]
            if len(partes) == 2:
                v3 = valores.get(m.group(2), partes[1])
                l = f"{m.group(1)}{m.group(2)}{m.group(3)}{partes[0]}, {partes[1]}, {v3},{m.group(5) or ''}"
        out.append(l)
    return re.sub(r"(?m)^(\s*max_dom\s*=\s*)2", r"\g<1>3", "\n".join(out) + "\n")


def _wps_nml(p, ini, fin, prefijo):
    t = (PLANTILLAS / "namelist.wps").read_text()
    for a, b in [("__INICIO__", ini), ("__FIN__", fin), ("__PREFIJO__", prefijo), ("__GEOG__", f"{GEOG}/"),
                 ("__LAT__", f"{p.lat:.4f}"), ("__LON__", f"{p.lon:.4f}"), ("__PROY__", proyeccion(p.lat))]:
        t = t.replace(a, b)
    if n_dominios(p) == 3:
        n, i0 = p.d03_celdas, inicio_d03(p.d03_celdas)
        # Terreno GMTED2010 30" y uso del suelo CGLC-MODIS-LCZ (100 m): la mayor resolución disponible en WPS_GEOG
        t = _columna_d03(t, dict(parent_id="2", parent_grid_ratio="3", i_parent_start=str(i0), j_parent_start=str(i0),
                                 e_we=str(n), e_sn=str(n)))
    return t


def _wrf_nml(p, ini, fin, hf):
    t = (PLANTILLAS / "namelist.input").read_text()
    topo = topo_por_dominio(p)
    for a, b in [("__SY__", f"{ini.year}"), ("__SM__", f"{ini.month:02d}"), ("__SD__", f"{ini.day:02d}"),
                 ("__EY__", f"{fin.year}"), ("__EM__", f"{fin.month:02d}"), ("__ED__", f"{fin.day:02d}"), ("__HF__", f"{hf:02d}"),
                 ("__PBL__", "5" if p.pbl == "mynn" else "1"), ("__TOPO1__", str(topo[0])), ("__TOPO2__", str(topo[1]))]:
        t = t.replace(a, b)
    if n_dominios(p) == 3:
        n, i0 = p.d03_celdas, inicio_d03(p.d03_celdas)
        # d03: 2 km, paso de tiempo con razón 3 respecto a d02, sin cúmulos, sin nudging, misma física que d02
        t = _columna_d03(t, dict(dx="2000", dy="2000", e_we=str(n), e_sn=str(n), grid_id="3", parent_id="2",
                                 i_parent_start=str(i0), j_parent_start=str(i0), parent_grid_ratio="3", parent_time_step_ratio="3",
                                 topo_wind=str(topo[2]), cu_physics="0", grid_fdda="0", gfdda_end_h="0"))
    return t


def trabajo_wps(p):
    """Copia de trabajo de WPS por proyecto (los ejecutables se enlazan)."""
    d = p.carpeta / "wrf" / "wps"
    if not d.exists():
        d.mkdir(parents=True)
        for f in ["geogrid.exe", "ungrib.exe", "metgrid.exe", "link_grib.csh"]:
            os.symlink(WPS_DIR / f, d / f)
        for sub in ["geogrid", "metgrid"]:
            (d / sub).mkdir()
            for f in (WPS_DIR / sub).glob("*.TBL*"):
                os.symlink(f, d / sub / f.name)
        shutil.copy(WPS_DIR / "ungrib" / "Variable_Tables" / "Vtable.ECMWF", d / "Vtable")
        os.remove(d / "geogrid" / "GEOGRID.TBL") if (d / "geogrid" / "GEOGRID.TBL").exists() else None
        os.symlink(WPS_DIR / "geogrid" / "GEOGRID.TBL.ARW_LCZ", d / "geogrid" / "GEOGRID.TBL")
    return d


def dominios(p, log):
    d = trabajo_wps(p); ult = d / f"geo_em.{dominio_salida(p)}.nc"
    if ult.exists():
        return
    if n_dominios(p) == 3 and (err := revisar_d03(p.d03_celdas)):
        raise RuntimeError(f"Tamaño de d03 no válido: {err}")
    (d / "namelist.wps").write_text(_wps_nml(p, f"{p.anio}-01-01_00:00:00", f"{p.anio}-01-02_00:00:00", "ERA5PL"))
    correr("./geogrid.exe", d, log)
    if not ult.exists():
        raise RuntimeError("geogrid no generó los dominios (ver registro)")


# ------------------------------------------------------------------ ERA5
NIVELES = ["1", "2", "3", "5", "7", "10", "20", "30", "50", "70", "100", "125", "150", "175", "200", "225", "250", "300",
           "350", "400", "450", "500", "550", "600", "650", "700", "750", "775", "800", "825", "850", "875", "900", "925",
           "950", "975", "1000"]
VAR_PL = ["geopotential", "temperature", "u_component_of_wind", "v_component_of_wind", "relative_humidity", "specific_humidity"]
VAR_SFC = ["10m_u_component_of_wind", "10m_v_component_of_wind", "2m_temperature", "2m_dewpoint_temperature",
           "mean_sea_level_pressure", "surface_pressure", "sea_surface_temperature", "skin_temperature", "sea_ice_cover",
           "land_sea_mask", "geopotential", "snow_depth", "soil_temperature_level_1", "soil_temperature_level_2",
           "soil_temperature_level_3", "soil_temperature_level_4", "volumetric_soil_water_layer_1",
           "volumetric_soil_water_layer_2", "volumetric_soil_water_layer_3", "volumetric_soil_water_layer_4"]


def periodos_era5(anio, meses=None):
    """Meses de ERA5 a descargar. Año completo: los 12 meses más el 31-dic anterior y el 1-ene siguiente.
    Prueba de pocos meses: solo esos meses y los vecinos completos (el día de ajuste y el cierre en hora local caen en ellos;
    se bajan completos para que otro proyecto del mismo año pueda reutilizarlos)."""
    todos = lambda m: list(range(1, calendar.monthrange(anio, m)[1] + 1))
    meses = sorted(set(meses or range(1, 13)))
    usar = sorted({x for m in meses for x in (m - 1, m, m + 1) if 1 <= x <= 12})
    per = [(anio - 1, 12, [31])] if 1 in meses else []
    per += [(anio, m, todos(m)) for m in usar]
    per += [(anio + 1, 1, [1])] if 12 in meses else []
    return per


def caja_era5(p):
    """Recorte de ERA5 [N, O, S, E] que cubre d01 (91 x 18 km = 1620 km) con margen. ±10° basta en el trópico; en latitudes
    medias (proyección Lambert) el dominio abarca más grados de longitud: a 36° S llega a ±10,3°, así que se amplía."""
    import math
    medio_lon = max(10, round(8.4 / math.cos(math.radians(min(abs(p.lat) + 7.5, 80))) + 0.5))
    return [round(p.lat + 10), round(p.lon - medio_lon), round(p.lat - 10), round(p.lon + medio_lon)], medio_lon


def carpeta_era5(p):
    # la descarga se comparte entre proyectos cercanos del mismo año (recorte redondeado)
    (n, w, _, _), m = caja_era5(p)
    return DATOS / "era5" / (f"{p.anio}_N{n}_W{abs(w)}" + (f"_L{m}" if m != 10 else ""))


def descargar_era5(p, log, avance):
    import cdsapi
    if not CDSAPI_RC.exists():
        raise RuntimeError("Falta la clave de Copernicus: guárdala en la página Configuración de la app")
    os.environ["CDSAPI_RC"] = str(CDSAPI_RC)
    d = carpeta_era5(p); d.mkdir(parents=True, exist_ok=True)
    if not list(d.glob("*")): espacio(d, 30 if len(p.meses) > 3 else 10, "la descarga de ERA5 (unos 25 GB por año completo)")
    area = caja_era5(p)[0]   # N, W, S, E
    c = cdsapi.Client(quiet=True)
    per = periodos_era5(p.anio, p.meses); tareas = [(a, m, ds, t) for a, m, ds in per for t in ("pl", "sfc")]
    for k, (a, m, dias, tipo) in enumerate(tareas):
        f = d / f"era5_{tipo}_{a}-{m:02d}.grib"
        if not (f.exists() and f.stat().st_size > 0):
            req = {"product_type": ["reanalysis"], "variable": VAR_PL if tipo == "pl" else VAR_SFC,
                   "year": [str(a)], "month": [f"{m:02d}"], "day": [f"{x:02d}" for x in dias],
                   "time": [f"{h:02d}:00" for h in range(0, 24, 3)], "area": area,
                   "data_format": "grib", "download_format": "unarchived"}
            if tipo == "pl":
                req["pressure_level"] = NIVELES
            with open(log, "a") as fh: fh.write(f"ERA5 {tipo} {a}-{m:02d}\n")
            c.retrieve("reanalysis-era5-pressure-levels" if tipo == "pl" else "reanalysis-era5-single-levels", req,
                       str(f) + ".parcial")
            os.replace(str(f) + ".parcial", f)
        avance((k + 1) / len(tareas))


# ------------------------------------------------------------------ WRF
def periodos_wrf(anio):
    """Un periodo por mes con 24 h de arranque; diciembre llega a las 06 UTC del 1-ene (hora local completa)."""
    out = []
    for m in range(1, 13):
        ini = dt.date(anio, m, 1) - dt.timedelta(days=1)
        fin = dt.date(anio + (m == 12), 1 if m == 12 else m + 1, 1)
        out.append((f"{anio}-{m:02d}", ini, fin, 6 if m == 12 else 0))
    return out


def trabajo_wrf(p):
    d = p.carpeta / "wrf" / "run"
    if not d.exists():
        d.mkdir(parents=True)
        for f in (WRF_DIR / "run").iterdir():
            if f.name.startswith("namelist"):
                continue
            os.symlink(f.resolve(), d / f.name)
    return d


def _mpirun(n):
    """MPICH (el de la imagen) no acepta --allow-run-as-root; Open MPI lo exige al correr como root."""
    if not shutil.which("mpirun"): return ""
    v = subprocess.run(["mpirun", "--version"], capture_output=True, text=True).stdout
    return f"mpirun {'--allow-run-as-root ' if 'Open MPI' in v else ''}-np {n}"


def correr_periodo(p, etiq, ini, fin, hf, log):
    salida = p.carpeta / "wrf" / "salidas" / etiq
    if (salida / ".listo").exists():
        return
    wps = trabajo_wps(p); run = trabajo_wrf(p); e5 = carpeta_era5(p)
    meses, m = [], dt.date(ini.year, ini.month, 1)
    while m <= fin:
        meses.append((m.year, m.month)); m = dt.date(m.year + (m.month == 12), 1 if m.month == 12 else m.month + 1, 1)
    for f in glob.glob(str(wps / "GRIBFILE.*")) + glob.glob(str(wps / "ERA5*:*")) + glob.glob(str(wps / "met_em.d0*")):
        os.remove(f)
    s_ini, s_fin = f"{ini:%Y-%m-%d}_00:00:00", f"{fin:%Y-%m-%d}_{hf:02d}:00:00"
    for tipo, pref in [("pl", "ERA5PL"), ("sfc", "ERA5SFC")]:
        arch = [str(e5 / f"era5_{tipo}_{a}-{m:02d}.grib") for a, m in meses if (e5 / f"era5_{tipo}_{a}-{m:02d}.grib").exists()]
        correr("./link_grib.csh " + " ".join(arch), wps, log)
        (wps / "namelist.wps").write_text(_wps_nml(p, s_ini, s_fin, pref))
        correr("./ungrib.exe", wps, log)
        for f in glob.glob(str(wps / "GRIBFILE.*")): os.remove(f)
    correr("./metgrid.exe", wps, log)
    if not glob.glob(str(wps / f"met_em.{dominio_salida(p)}.*")):
        raise RuntimeError(f"metgrid falló en {etiq} (ver registro)")
    for f in glob.glob(str(wps / "ERA5*:*")): os.remove(f)
    for pat in ["met_em.d0*", "wrfinput_d0*", "wrfbdy_d01", "wrffdda_d0*", "wrflowinp_d0*", "rsl.*", "wrfout_d0*"]:
        for f in glob.glob(str(run / pat)):
            if os.path.islink(f) or os.path.isfile(f): os.remove(f)
    for f in glob.glob(str(wps / "met_em.d0*")):
        os.symlink(f, run / os.path.basename(f))
    (run / "namelist.input").write_text(_wrf_nml(p, ini, fin, hf))
    mpi = _mpirun(p.nucleos)
    for exe, ok in [("real.exe", "SUCCESS COMPLETE REAL"), ("wrf.exe", "SUCCESS COMPLETE WRF")]:
        t0 = time.time()
        correr(f"ulimit -s unlimited; {mpi} ./{exe}", run, log)
        if exe == "wrf.exe": _tiempo(p, etiq, ini, fin, hf, time.time() - t0, log)
        rsl = run / "rsl.error.0000"
        if exe == "real.exe" and p.nucleos > 1 and rsl.exists() and not (run / f"rsl.error.{p.nucleos - 1:04d}").exists():
            raise RuntimeError("MPI no repartió el trabajo entre los núcleos (corrieron copias independientes). "
                               "Actualice la app desde GitHub y ejecute INICIAR.bat para recompilar.")
        if not (rsl.exists() and ok in rsl.read_text(errors="ignore")):
            if rsl.exists():
                shutil.copy(rsl, p.carpeta / f"rsl_{exe}_{etiq}.txt")
                with open(log, "a") as fh:
                    fh.write(f"\n--- últimas líneas de rsl.error.0000 ({exe}, {etiq}) ---\n")
                    fh.write("\n".join(rsl.read_text(errors="ignore").splitlines()[-40:]) + "\n")
            raise RuntimeError(f"{exe} falló en {etiq} (ver rsl_{exe}_{etiq}.txt)")
    salida.mkdir(parents=True, exist_ok=True)
    for f in glob.glob(str(run / "wrfout_d02*")) + glob.glob(str(run / "wrfout_d03*")):
        shutil.move(f, salida / os.path.basename(f))
    for f in glob.glob(str(run / "wrfout_d01*")) + glob.glob(str(wps / "met_em.d0*")) + glob.glob(str(run / "met_em.d0*")):
        os.remove(f)
    (salida / ".listo").write_text("ok")


def _tiempo(p, etiq, ini, fin, hf, seg, log):
    """Registra el tiempo de wrf.exe por día simulado (incluido el día de ajuste) para estimar el costo."""
    dias = (fin - ini).days + hf / 24
    r = dict(periodo=etiq, dias_simulados=round(dias, 2), minutos=round(seg / 60, 1), min_por_dia=round(seg / 60 / max(dias, 1e-6), 1),
             dominios=n_dominios(p), d03_celdas=p.d03_celdas if n_dominios(p) == 3 else None, topo_wind=topo_por_dominio(p),
             nucleos=p.nucleos, fecha=time.strftime("%Y-%m-%d %H:%M"))
    with open(log, "a") as fh:
        fh.write(f"\nTiempo de wrf.exe en {etiq}: {r['minutos']} min para {dias:g} días = {r['min_por_dia']} min por día simulado "
                 f"({r['dominios']} dominios, {p.nucleos} núcleos)\n")
    f = p.carpeta / "tiempos_wrf.json"
    t = json.loads(f.read_text()) if f.exists() else []
    f.write_text(json.dumps(t + [r], indent=1, ensure_ascii=False))


def periodos_proyecto(p):
    """Periodos de los meses elegidos; si el mes siguiente no se simula, se extiende 6 h para completar el día en hora local."""
    per = []
    for etiq, ini, fin, hf in periodos_wrf(p.anio):
        m = int(etiq[-2:])
        if m in p.meses:
            per.append((etiq, ini, fin, 6 if (m + 1) not in p.meses else hf))
    return per


def correr_anio(p, log, avance):
    per = periodos_proyecto(p)
    espacio(p.carpeta, 20, "la simulación WRF (unos 15 GB)")
    for k, (etiq, ini, fin, hf) in enumerate(per):
        avance(k / len(per), f"Corriendo {etiq}")
        correr_periodo(p, etiq, ini, fin, hf, log)
    avance(1.0, "Año completo" if p.anio_completo else f"{len(per)} mes(es) simulado(s)")


def archivos_wrfout(p, dominio=None):
    """wrfout del dominio de salida (d03 si está activo, si no d02) del año sin el día de arranque, en orden,
    incluido 00-06 UTC del 1-ene siguiente."""
    s = p.carpeta / "wrf" / "salidas"; out = []; d = dominio or dominio_salida(p)
    for m in sorted(p.meses):
        out += sorted(glob.glob(str(s / f"{p.anio}-{m:02d}" / f"wrfout_{d}_{p.anio}-{m:02d}-*")))
        if m < 12 and (m + 1) not in p.meses:
            out += sorted(glob.glob(str(s / f"{p.anio}-{m:02d}" / f"wrfout_{d}_{p.anio}-{m + 1:02d}-01_*")))
    if 12 in p.meses:
        out += sorted(glob.glob(str(s / f"{p.anio}-12" / f"wrfout_{d}_{p.anio + 1}-01-01_*")))
    return out
