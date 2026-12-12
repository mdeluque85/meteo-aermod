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
    assert "__PBL__" in t and "__TOPO__" in t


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


def test_isd_lectura():
    from meteo import isd
    csv = (b'"STATION","DATE","SOURCE","LATITUDE","LONGITUDE","ELEVATION","NAME","REPORT_TYPE","CALL_SIGN","QUALITY_CONTROL","WND","CIG","VIS","TMP","DEW"\n'
           b'"84628099999","2025-01-01T05:00:00","4","-12.0","-77.1","13","LIMA","FM-15","SPJC","V020","180,1,N,0041,1","x","x","+0215,1","+0180,1"\n'
           b'"84628099999","2025-01-01T05:20:00","4","-12.0","-77.1","13","LIMA","FM-16","SPJC","V020","200,1,N,0080,1","x","x","+0300,1","+0180,1"\n'
           b'"84628099999","2025-01-01T06:00:00","4","-12.0","-77.1","13","LIMA","FM-15","SPJC","V020","999,9,C,0000,1","x","x","+9999,9","+0180,1"\n')
    h = isd.leer(csv, -5)
    assert h.loc["2025-01-01 00:00", "T"] == 21.5 and h.loc["2025-01-01 00:00", "VV"] == 4.1 and h.loc["2025-01-01 00:00", "DV"] == 180
    assert h.loc["2025-01-01 01:00", "VV"] == 0.0 and h["T"].isna().sum() == 1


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


def test_inmet_lectura(tmp_path):
    import zipfile
    from meteo import inmet
    csv = ("REGIAO:;SE\nUF:;SP\nESTACAO:;SAO PAULO - MIRANTE\nCODIGO (WMO):;A701\nLATITUDE:;-23,49638888\nLONGITUDE:;-46,62\n"
           "ALTITUDE:;785,16\nDATA DE FUNDACAO:;25/07/06\n"
           "Data;Hora UTC;PRECIPITAÇÃO TOTAL, HORÁRIO (mm);TEMPERATURA DO AR - BULBO SECO, HORARIA (°C);"
           "UMIDADE RELATIVA DO AR, HORARIA (%);VENTO, DIREÇÃO HORARIA (gr) (° (gr));VENTO, RAJADA MAXIMA (m/s);VENTO, VELOCIDADE HORARIA (m/s);\n"
           "2025/01/01;0300 UTC;0;22,4;81;140;3,1;1,2;\n2025/01/01;0400 UTC;0;-9999;80;150;2,8;0;\n")
    z = tmp_path / "inmet_2025.zip"
    with zipfile.ZipFile(z, "w") as zf: zf.writestr("2025/INMET_SE_SP_A701_SAO PAULO - MIRANTE_01-01-2025_A_31-12-2025.CSV", csv.encode("latin-1"))
    est = inmet.estaciones(-23.55, -46.63, 2025, 30, z)
    assert len(est) == 1 and est[0]["codigo"] == "A701" and est[0]["dist_km"] < 10
    h = inmet.serie(est[0], 2025, -3, z)
    assert h.loc["2025-01-01 00:00", "T"] == 22.4 and h.loc["2025-01-01 00:00", "DV"] == 140
    assert h["T"].isna().loc["2025-01-01 01:00"] and h.loc["2025-01-01 01:00", "VV"] == 0 and h["DV"].isna().loc["2025-01-01 01:00"]


def test_datos_propios(tmp_path):
    from meteo import propios
    f = tmp_path / "obs.csv"
    f.write_text("estacion;lat;lon;fecha;vel_viento;dir_viento\nProy;7,16;-73,29;2025-01-01 05:00;1,5;90\nProy;7,16;-73,29;2025-01-01 06:00;2,0;100\n")
    est = propios.estaciones(f, 7.158, -73.288)
    assert est[0]["variables"] == ["vel_viento", "dir_viento"] and est[0]["dist_km"] < 1
    h = propios.serie(f, est[0], 2025, -5, "utc")
    assert h.loc["2025-01-01 00:00", "VV"] == 1.5 and h.loc["2025-01-01 01:00", "DV"] == 100 and h["T"].isna().all()


def test_dmc_lectura():
    from meteo import dmc
    reg = [{"momento": "2025-01-01 04:00:00", "temperatura": "18.0 °C", "humedadRelativa": "70 %",
            "fuerzaDelVientoPromedio10Minutos": "10.0 kt", "direccionDelVientoPromedio10Minutos": "200 °"},
           {"momento": "2025-01-01 04:15:00", "temperatura": "19.0 °C", "humedadRelativa": "72 %",
            "fuerzaDelVientoPromedio10Minutos": "6.0 kt", "direccionDelVientoPromedio10Minutos": "220 °"},
           {"momento": "2025-01-01 05:00:00", "temperatura": None, "humedadRelativa": "75 %",
            "fuerzaDelVientoPromedio10Minutos": "0.0 kt", "direccionDelVientoPromedio10Minutos": "0 °"}]
    h = dmc.leer(reg, -4)
    assert h.loc["2025-01-01 00:00", "T"] == 18.5 and abs(h.loc["2025-01-01 00:00", "VV"] - 8 * dmc.KT) < 1e-9
    assert h.loc["2025-01-01 00:00", "DV"] == 200 and h["DV"].isna().loc["2025-01-01 01:00"] and h["T"].isna().loc["2025-01-01 01:00"]


def test_dmc_credenciales_sin_token_en_errores(tmp_path):
    from meteo import dmc
    dmc.guardar_credenciales(tmp_path, "a@b.cl", "SECRETO123")
    assert dmc.credenciales(tmp_path)["token"] == "SECRETO123"
    def falla(u): raise RuntimeError(f"No se pudo consultar {u}")
    try:
        dmc.estaciones(-33.4, -70.6, 50, falla, dmc.credenciales(tmp_path))
    except RuntimeError as ex:
        assert "SECRETO123" not in str(ex) and "a@b.cl" not in str(ex)


def test_smn_lectura(tmp_path):
    from meteo import smn
    (tmp_path / "smn_estaciones.txt").write_text(
        "NOMBRE                         PROVINCIA                              LATITUD          LONGITUD       ALTURA  NRO   NroOACI\n"
        "                                                                    [gr]    [min]    [gr]    [min]       [m]\n"
        "AEROPARQUE AERO                CAPITAL FEDERAL                      -34      33       -58      25          6  87582 SABE\n",
        encoding="latin-1")
    est = smn.estaciones(-34.6, -58.38, 30, None, tmp_path)
    assert est[0]["codigo"] == "87582" and est[0]["dist_km"] < 10
    txt = ("FECHA     HORA  TEMP   HUM   PNM    DD    FF     NOMBRE\n         [HOA]  [ºC]   [%]  [hPa]  [gr] [km/hr]\n"
           "15012025     0  25.3   72  1009.7  100   36     AEROPARQUE AERO\n"
           "15012025     1  25.3   76            0    0     AEROPARQUE AERO\n")
    d = smn.leer_dia(txt)
    h = smn.serie(est[0], d, 2025, -3)
    assert h.loc["2025-01-15 00:00", "T"] == 25.3 and h.loc["2025-01-15 00:00", "VV"] == 10 and h.loc["2025-01-15 00:00", "DV"] == 100
    assert h.loc["2025-01-15 01:00", "VV"] == 0 and h["DV"].isna().loc["2025-01-15 01:00"] and h["HR"].loc["2025-01-15 01:00"] == 76
