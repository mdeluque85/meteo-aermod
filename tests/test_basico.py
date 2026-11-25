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
