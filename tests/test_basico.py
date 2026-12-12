import numpy as np
"""Pruebas rápidas sin WRF: coordenadas, plantillas, periodos y superficie."""
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("METEO_PROYECTOS", tempfile.mkdtemp())
from meteo import colombia, wrf
from meteo.config import Proyecto, nuevo_id


def test_colombia():
    assert colombia.en_colombia(10.7268, -74.8275)          # Santo Tomás
    assert colombia.en_colombia(4.6097, -74.0817)           # Bogotá
    assert not colombia.en_colombia(9.0, -79.5)             # Panamá
    lat, lon = colombia.plano_a_geo(*colombia.geo_a_plano(10.7268, -74.8275))
    assert abs(lat - 10.7268) < 1e-6 and abs(lon + 74.8275) < 1e-6


def test_plantilla_wps():
    p = Proyecto("Prueba", 4.6097, -74.0817, 2024, id="p")
    t = wrf._wps_nml(p, "2024-01-01_00:00:00", "2024-01-02_00:00:00", "ERA5PL")
    assert "ref_lat   =  4.6097" in t and "stand_lon =  -74.0817" in t and "__" not in t


def test_periodos():
    per = wrf.periodos_wrf(2024)
    assert len(per) == 12 and per[0][1].isoformat() == "2023-12-31" and per[-1][3] == 6
    assert len(wrf.periodos_era5(2024)) == 14
    assert [(a, m, len(d)) for a, m, d in wrf.periodos_era5(2025, [5])] == [(2025, 4, 30), (2025, 5, 31), (2025, 6, 30)]
    assert wrf.periodos_era5(2025, [1])[0] == (2024, 12, [31]) and wrf.periodos_era5(2025, [12])[-1] == (2026, 1, [1])


def test_id():
    assert nuevo_id("Mina Las Dunas – Santo Tomás", 2025).startswith("Mina_Las_Dunas_Santo_Tomas_2025")


def test_mapas_capas():
    from meteo import mapas
    m = mapas._capa("municipios.gpkg"); P = mapas._xy(10.7268, -74.8275)
    assert m[m.contains(P)].MPIO_CNMBR.iloc[0].upper().startswith("SANTO TOM")
    e = mapas.ajustar((0, 0, 1000, 1000)); assert abs((e[2] - e[0]) / (e[3] - e[1]) - (mapas.MAP[2] * mapas.FW) / (mapas.MAP[3] * mapas.FH)) < 1e-9


def test_rango_meses():
    from meteo.informe import _rango
    assert _rango([12, 1, 2, 3]) == "diciembre a marzo" and _rango(range(4, 12)) == "abril a noviembre"


def test_prueba_configuracion():
    p = Proyecto("Prueba", 3.93, -73.73, 2025, id="p", pbl="mynn", meses=[1])
    per = wrf.periodos_proyecto(p)
    assert len(per) == 1 and per[0][0] == "2025-01" and per[0][3] == 6 and not p.anio_completo
    q = Proyecto("Prueba", 3.93, -73.73, 2025, id="q")
    assert len(wrf.periodos_proyecto(q)) == 12 and q.anio_completo and [x[3] for x in wrf.periodos_proyecto(q)][:11] == [0] * 11
    t = (wrf.PLANTILLAS / "namelist.input").read_text()
    assert "__PBL__" in t and "__TOPO1__" in t and "__TOPO2__" in t


def test_region_latinoamerica():
    from meteo import region
    casos = {(7.158, -73.288): ("COL", -5, 9377), (-12.05, -77.04): ("PER", -5, 32718), (-33.45, -70.66): ("CHL", -4, 32719),
             (19.43, -99.13): ("MEX", -6, 32614), (-23.55, -46.63): ("BRA", -3, 32723), (-34.6, -58.38): ("ARG", -3, 32721)}
    for (la, lo), (iso, utc, epsg) in casos.items():
        r = region.info(la, lo, 2025)
        assert (r["pais"], r["utc"], r["epsg"]) == (iso, utc, epsg), (la, lo, r)
    assert region.pais(40.4, -3.7) is None                        # Madrid: fuera de la región
    p = Proyecto("Lima", -12.05, -77.04, 2025, id="lima")
    assert p.pais == "PER" and p.utc == -5 and p.utc_txt == "UTC-5"


def test_proyeccion_y_temporadas():
    from meteo import superficie
    assert wrf.proyeccion(7) == "mercator" and wrf.proyeccion(-33) == "lambert"
    assert superficie.meses_latentes(-33.4) == [6, 7, 8] and superficie.meses_latentes(25.7) == [12, 1, 2]
    lluvia = {m: (20 if m in (1, 2, 12) else 150) for m in range(1, 13)}
    assert superficie.meses_latentes(7.2, lluvia) == [1, 2, 12]
    t = wrf._wps_nml(Proyecto("S", -33.45, -70.66, 2025, id="s"), "2025-01-01_00:00:00", "2025-01-02_00:00:00", "ERA5PL")
    assert "map_proj  = 'lambert'" in t and "__" not in t


def test_ghcnh_lectura_y_listado():
    from meteo import ghcnh
    cab = ("STATION|Station_name|DATE|Year|Month|Day|Hour|Minute|LATITUDE|LONGITUDE|ELEVATION|temperature|temperature_Measurement_Code|"
           "temperature_Quality_Code|dew_point_temperature|dew_point_temperature_Quality_Code|relative_humidity|relative_humidity_Quality_Code|"
           "relative_humidity_Measurement_Code|wind_speed|wind_speed_Measurement_Code|wind_speed_Quality_Code|wind_direction|"
           "wind_direction_Measurement_Code|wind_direction_Quality_Code\n")
    filas = ["COI0000SKBG|PALONEGRO|2025-01-01T05:00:00|2025|01|01|05|00|7.1|-73.2|1189|21.5||1|18.0|1|81||D|4.1|N|1|180|N|1",
             "COI0000SKBG|PALONEGRO|2025-01-01T05:20:00|2025|01|01|05|20|7.1|-73.2|1189|30.0||1|18.0|1|50||D|8.0|N|1|200|N|1",
             "COI0000SKBG|PALONEGRO|2025-01-01T06:00:00|2025|01|01|06|00|7.1|-73.2|1189|25.0||3|18.0|1|||D|0.0|C|1|999|C|1",
             "COI0000SKBG|PALONEGRO|2025-01-01T07:00:00|2025|01|01|07|00|7.1|-73.2|1189|20.0||f|18.0|1|90||D|2.0|V|1|999|V|1"]
    h = ghcnh.leer((cab + "\n".join(filas) + "\n").encode(), -5)
    assert h.loc["2025-01-01 00:00", "T"] == 21.5 and h.loc["2025-01-01 00:00", "VV"] == 4.1 and h.loc["2025-01-01 00:00", "DV"] == 180
    assert np.isnan(h.loc["2025-01-01 01:00", "T"]) and h.loc["2025-01-01 01:00", "VV"] == 0.0 and np.isnan(h.loc["2025-01-01 01:00", "DV"])
    assert np.isnan(h.loc["2025-01-01 01:00", "HR"])                 # sin HR reportada y sin T válida para calcularla
    assert np.isnan(h.loc["2025-01-01 02:00", "T"]) and np.isnan(h.loc["2025-01-01 02:00", "DV"]) and h.loc["2025-01-01 02:00", "VV"] == 2.0
    xml = (b"<ListBucketResult><Contents><Key>hourly/access/by-year/2025/psv/GHCNh_COI0000SKBG_2025.psv</Key><Size>4000000</Size></Contents>"
           b"<Contents><Key>hourly/access/by-year/2025/psv/GHCNh_COU084027-1_2025.psv</Key><Size>900</Size></Contents></ListBucketResult>")
    assert ghcnh.con_archivo(2025, ["CO"], lambda u: xml) == {"COI0000SKBG": 4000000, "COU084027-1": 900}


def test_datos_propios(tmp_path):
    from meteo import propios
    f = tmp_path / "obs.csv"
    f.write_text("estacion;lat;lon;fecha;vel_viento;dir_viento\nProy;7,16;-73,29;2025-01-01 05:00;1,5;90\nProy;7,16;-73,29;2025-01-01 06:00;2,0;100\n")
    est = propios.estaciones(f, 7.158, -73.288)
    assert est[0]["variables"] == ["vel_viento", "dir_viento"] and est[0]["dist_km"] < 1
    h = propios.serie(f, est[0], 2025, -5, "utc")
    assert h.loc["2025-01-01 00:00", "VV"] == 1.5 and h.loc["2025-01-01 01:00", "DV"] == 100 and h["T"].isna().all()


def test_d03_y_topo_por_dominio():
    import datetime as dt
    from meteo import wrf
    from meteo.config import Proyecto
    assert wrf.revisar_d03(37) is None and wrf.revisar_d03(38) and wrf.revisar_d03(136) and wrf.inicio_d03(37) == 22
    p = Proyecto("L", 7.158, -73.288, 2025, id="l", d03=True, topo_wind_dom=[1, 0, 1])
    assert wrf.n_dominios(p) == 3 and wrf.dominio_salida(p) == "d03" and wrf.topo_por_dominio(p) == [1, 0, 1]
    w = wrf._wps_nml(p, "2025-09-30_00:00:00", "2025-10-03_00:00:00", "ERA5PL")
    assert "max_dom          = 3" in w and "e_we              = 91, 55, 37," in w and "i_parent_start    = 1, 37, 22," in w
    assert "fg_name         = 'ERA5PL','ERA5SFC'," in w
    t = wrf._wrf_nml(p, dt.date(2025, 9, 30), dt.date(2025, 10, 3), 0)
    for frag in ["max_dom                = 3", "dx                     = 18000, 6000, 2000,", "parent_time_step_ratio = 1, 3, 3,",
                 "cu_physics         = 3, 3, 0,", "grid_fdda             = 1, 0, 0,", "topo_wind          = 1, 0, 1,",
                 "nested         = .false., .true., .true.,", "time_step              = 90,"]:
        assert frag in t, frag
    q = Proyecto("L", 7.158, -73.288, 2025, id="l", topo_wind=1)
    t2 = wrf._wrf_nml(q, dt.date(2025, 9, 30), dt.date(2025, 10, 3), 0)
    assert "max_dom                = 2" in t2 and "topo_wind          = 1,     1," in t2 and wrf.dominio_salida(q) == "d02"
    assert wrf.topo_por_dominio(Proyecto("L", 7.158, -73.288, 2025, id="l", topo_wind=1, pbl="mynn")) == [0, 0]


def test_diagnostico_viento():
    import pandas as pd
    from meteo import validacion as V
    idx = pd.date_range("2025-10-01", periods=48, freq="1h")
    j = pd.DataFrame(dict(o=[0.5, 1.5, 2.5, 3.5, 5.0, 7.0] * 8, m=[1.5, 2.0, 3.0, 4.0, 5.5, 6.0] * 8), index=idx)
    cl, dn, ci = V.diagnostico_viento({"X": j})
    x = cl[(cl.estacion == "X") & (cl.clase_obs_ms == "< 1")].iloc[0]
    assert x.n == 8 and x.sesgo == 1.0 and cl[(cl.estacion == "X") & (cl.clase_obs_ms == "> 6")].iloc[0].sesgo == -1.0
    assert set(dn.periodo) == {"Día (06-18 h)", "Noche (18-06 h)"} and dn.n.sum() == 48 and len(ci) == 24


def test_caja_era5_cubre_d01():
    from meteo import wrf
    from meteo.config import Proyecto
    # dominios reales medidos en geo_em.d01 (longitud mínima y máxima de las esquinas)
    for lat, lon, lo_min, lo_max in [(-36.588, -64.276, -74.26, -54.29), (20.937, -89.658, -97.85, -81.47),
                                     (-23.445, -70.445, -78.84, -62.05), (-6.787, -79.828, -87.17, -72.49)]:
        (n, w, s_, e), m = wrf.caja_era5(Proyecto("x", lat, lon, 2025, id="x"))
        assert w <= lo_min - 0.5 and e >= lo_max + 0.5, (lat, w, e)
    assert wrf.caja_era5(Proyecto("x", 7.16, -73.29, 2025, id="x"))[1] == 10   # trópico: igual que antes (reutiliza descargas)
