"""Rutas, parámetros fijos y estado de los proyectos."""
import json, os, re, time, unicodedata
from dataclasses import dataclass, asdict, field
from pathlib import Path

DATOS = Path(os.environ.get("METEO_DATOS", "./datos"))
PROYECTOS = Path(os.environ.get("METEO_PROYECTOS", "./proyectos"))
WRF_DIR = Path(os.environ.get("WRF_DIR", "/opt/meteo/WRF"))
WPS_DIR = Path(os.environ.get("WPS_DIR", "/opt/meteo/WPS"))
MMIF_EXE = os.environ.get("MMIF_EXE", "/opt/meteo/bin/mmif")
AERMET_EXE = os.environ.get("AERMET_EXE", "/opt/meteo/bin/aermet")
CDSAPI_RC = Path(os.environ.get("CDSAPI_RC", str(Path.home() / ".cdsapirc")))
PLANTILLAS = Path(__file__).parent / "plantillas"

# Dominios: d01 18 km (91 x 91), d02 6 km (55 x 55) y d03 opcional de 2 km (37 x 37 por defecto), centrados en el proyecto
DOMINIO = dict(dx=18000, e_we=(91, 55), i_parent_start=37, ratio=3)

ETAPAS = [
    ("geog", "Datos geográficos de WRF"),
    ("dominios", "Dominios de WRF"),
    ("era5", "Descarga de ERA5"),
    ("wrf", "Simulación WRF (12 corridas mensuales)"),
    ("superficie", "Parámetros de superficie"),
    ("mmif_aermet", "MMIF y AERMET"),
    ("validacion", "Validación con estaciones"),
    ("informe", "Gráficas, mapas e informe"),
    ("paquete", "Paquete de resultados"),
]


def slug(txt):
    t = unicodedata.normalize("NFKD", txt).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "_", t).strip("_")[:40] or "proyecto"


@dataclass
class Proyecto:
    nombre: str
    lat: float
    lon: float
    anio: int
    nucleos: int = 4
    validar: bool = True
    radio_km: float = 100.0
    cobertura: str = ""            # ruta del archivo de coberturas CORINE (opcional)
    campo_cobertura: str = ""      # campo con el código CORINE (N3)
    pbl: str = "ysu"               # capa límite: "ysu" (YSU) o "mynn" (MYNN 2.5)
    topo_wind: int = 0             # 1 = corrección del viento por relieve no resuelto (Jiménez y Dudhia, 2012); solo con YSU
    topo_wind_dom: list = field(default_factory=list)   # topo_wind por dominio [d01, d02, d03]; vacío = topo_wind en todos
    d03: bool = False              # tercer dominio de 2 km anidado en d02 (razón 3), centrado en el proyecto
    d03_celdas: int = 37           # puntos de malla de d03 por lado (e_we = e_sn); (n - 1) múltiplo de 3
    meses: list = field(default_factory=lambda: list(range(1, 13)))   # meses a simular (prueba de configuración = un mes)
    obs_propias: str = ""          # CSV de datos horarios del usuario para validar (opcional)
    obs_hora: str = "local"        # hora del CSV propio: "local" (estándar del proyecto) o "utc"
    meses_latentes: list = field(default_factory=list)   # meses de vegetación latente (vacío = automáticos)
    pais: str = ""                 # ISO3; se calcula con las coordenadas
    tz: str = ""                   # zona horaria IANA del punto
    utc: float = None              # desfase estándar (LST) usado por MMIF, AERMET y la validación
    epsg: int = 0                  # coordenadas planas: CTM12 en Colombia, UTM WGS84 en los demás países
    id: str = ""
    creado: str = field(default_factory=lambda: time.strftime("%Y-%m-%d %H:%M"))

    def __post_init__(self):
        if self.utc is None or not self.pais or not self.epsg:
            try:
                from .region import info
                r = info(self.lat, self.lon, self.anio)
            except Exception:                      # sin capas o sin timezonefinder: valores de Colombia
                r = dict(pais="COL", tz="America/Bogota", utc=-5, epsg=9377)
            self.pais = self.pais or r["pais"]; self.tz = self.tz or r["tz"]
            self.utc = r["utc"] if self.utc is None else self.utc; self.epsg = self.epsg or r["epsg"]

    @property
    def utc_txt(self):
        u = self.utc; h = int(abs(u)); m = int(round((abs(u) - h) * 60))
        return f"UTC{'-' if u < 0 else '+'}{h}" + (f":{m:02d}" if m else "")

    @property
    def carpeta(self) -> Path:
        return PROYECTOS / self.id

    def guardar(self):
        self.carpeta.mkdir(parents=True, exist_ok=True)
        (self.carpeta / "proyecto.json").write_text(json.dumps(asdict(self), indent=1, ensure_ascii=False))

    @classmethod
    def cargar(cls, carpeta):
        d = json.loads((Path(carpeta) / "proyecto.json").read_text())
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})

    @property
    def anio_completo(self):
        return sorted(self.meses) == list(range(1, 13))


def nuevo_id(nombre, anio):
    base = f"{slug(nombre)}_{anio}"; i = 1; pid = base
    while (PROYECTOS / pid).exists():
        i += 1; pid = f"{base}_{i}"
    return pid


# ---------------------------------------------------------------- estado
def leer_estado(p: Proyecto):
    f = p.carpeta / "estado.json"
    for _ in range(20):            # en Windows el archivo puede no verse un instante mientras se reemplaza
        try:
            return json.loads(f.read_text())
        except (FileNotFoundError, json.JSONDecodeError):
            if not f.with_suffix(".tmp").exists() and not f.exists(): break
            time.sleep(0.1)
    return {"general": "en_cola", "etapas": {k: {"estado": "pendiente", "avance": 0.0, "mensaje": ""} for k, _ in ETAPAS},
            "inicio": None, "fin": None}


def escribir_estado(p: Proyecto, e):
    f = p.carpeta / "estado.json"; tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(e, indent=1, ensure_ascii=False)); tmp.replace(f)


def listar_proyectos():
    if not PROYECTOS.exists():
        return []
    out = []
    for d in sorted(PROYECTOS.iterdir(), key=lambda d: d.stat().st_mtime, reverse=True):
        if (d / "proyecto.json").exists():
            p = Proyecto.cargar(d); out.append((p, leer_estado(p)))
    return out
