import sys, os, datetime as dt, zipfile, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import streamlit as st
import pandas as pd
from comun import encabezado
from meteo.config import Proyecto, nuevo_id, CDSAPI_RC, escribir_estado, leer_estado
from meteo import region

encabezado("Nuevo proyecto", "Llena los datos y dale Correr. El proyecto queda en cola y se corre en segundo plano.")

nombre = st.text_input("Nombre del proyecto", placeholder="Ej.: Mina Las Dunas – Santo Tomás")

st.markdown("##### Ubicación")
st.caption("Cualquier punto de Latinoamérica y el Caribe. El país, la zona horaria y el sistema de coordenadas se detectan solos.")
tipo = st.radio("Tipo de coordenadas", ["Geográficas (latitud y longitud)", "Planas MAGNA-SIRGAS Origen Nacional (CTM12, Colombia)",
                                        "Planas UTM (WGS 84)"], horizontal=True)
c1, c2 = st.columns(2)
if tipo.startswith("Planas MAGNA"):
    este = c1.number_input("Este (m)", value=4800000.0, step=100.0, format="%.1f")
    norte = c2.number_input("Norte (m)", value=2744000.0, step=100.0, format="%.1f")
    lat, lon = region.plano_a_geo(este, norte, 9377)
    st.caption(f"Equivale a {lat:.5f}° de latitud y {lon:.5f}° de longitud")
elif tipo.startswith("Planas UTM"):
    u1, u2 = st.columns(2)
    zona = u1.number_input("Zona UTM", 1, 60, 18); hemi = u2.radio("Hemisferio", ["Norte", "Sur"], horizontal=True)
    este = c1.number_input("Este (m)", value=500000.0, step=100.0, format="%.1f")
    norte = c2.number_input("Norte (m)", value=8600000.0 if hemi == "Sur" else 800000.0, step=100.0, format="%.1f")
    lat, lon = region.plano_a_geo(este, norte, (32700 if hemi == "Sur" else 32600) + int(zona))
    st.caption(f"Equivale a {lat:.5f}° de latitud y {lon:.5f}° de longitud")
else:
    lat = c1.number_input("Latitud (°, negativa al sur)", value=10.7268, step=0.0001, format="%.5f")
    lon = c2.number_input("Longitud (°, negativa al oeste)", value=-74.8275, step=0.0001, format="%.5f")

reg = region.info(lat, lon)
dentro = bool(reg["pais"])
if dentro:
    import pydeck as pdk
    fuente_val = "IDEAM (y NOAA GHCNh de respaldo)" if reg["pais"] == "COL" else "NOAA GHCNh (aeropuertos y estaciones sinópticas)"
    st.success(f"**{region.nombre_pais(reg['pais'])}** · zona horaria {reg['tz']} (hora estándar UTC{reg['utc']:+g}) · "
               f"coordenadas planas {region.nombre_crs(reg['epsg'])} · validación con {fuente_val}")
    st.pydeck_chart(pdk.Deck(map_provider="carto", map_style="light",
                             initial_view_state=pdk.ViewState(latitude=lat, longitude=lon, zoom=8),
                             layers=[pdk.Layer("ScatterplotLayer", data=pd.DataFrame({"lat": [lat], "lon": [lon]}),
                                               get_position="[lon, lat]", get_radius=1500, get_fill_color=[224, 33, 138])]))
else:
    st.error("Las coordenadas quedan fuera de Latinoamérica y el Caribe. Revísalas (por ahora la app trabaja proyectos en esta región).")

st.markdown("##### Modelación")
c1, c2, c3 = st.columns(3)
anio_max = dt.date.today().year - 1
anio = c1.selectbox("Año a modelar", list(range(anio_max, 2014, -1)), help="ERA5 publica cada año completo con unos meses de rezago.")
nucleos = c2.slider("Núcleos del equipo para WRF", 1, max(os.cpu_count() or 4, 2), min(6, os.cpu_count() or 4),
                    help="Más núcleos = más rápido. Deja al menos 1 o 2 libres para usar el computador.")
validar = c3.checkbox("Validar con estaciones meteorológicas", value=True)
radio = st.slider("Radio de búsqueda de estaciones (km)", 20, 200, 60 if reg.get("pais") == "COL" else 100,
                  help="En Colombia se usan las estaciones del IDEAM (red densa). En los demás países, las de NOAA GHCNh, que son sobre todo aeropuertos: conviene un radio amplio.") if validar else 60
obs_arch, obs_hora = None, "local"
if validar:
    with st.expander("Validar también con datos propios (opcional)"):
        from meteo import propios
        st.caption("CSV con una fila por hora: estacion, lat, lon, fecha (AAAA-MM-DD HH:MM), temperatura, humedad, vel_viento, "
                   "dir_viento. Sirve para una estación del proyecto o para datos comprados al servicio meteorológico. "
                   "Se suman a las estaciones oficiales.")
        st.download_button("Descargar plantilla", propios.PLANTILLA, file_name="plantilla_datos_propios.csv")
        obs_arch = st.file_uploader("Archivo de datos propios", type=["csv", "txt"])
        obs_hora = "utc" if st.radio("La hora del archivo está en", ["Hora local estándar del proyecto", "UTC"], horizontal=True) == "UTC" else "local"
        if obs_arch:
            try:
                tmp_o = os.path.join(tempfile.mkdtemp(), "obs.csv"); open(tmp_o, "wb").write(obs_arch.getbuffer())
                eo = propios.estaciones(tmp_o, lat, lon)
                st.success("Estaciones leídas: " + "; ".join(f"{e['nombre']} ({e['dist_km']:.0f} km: {', '.join(e['variables'])})" for e in eo))
            except Exception as ex:
                st.error(f"No se pudo leer el archivo: {ex}"); obs_arch = None

with st.expander("Opciones avanzadas del modelo WRF (pruebas de configuración)"):
    st.caption("Para comparar configuraciones contra las estaciones antes de correr el año completo. Por defecto: YSU, dos dominios (18/6 km), sin corrección de relieve, 12 meses.")
    a1, a2 = st.columns(2)
    pbl = a1.radio("Capa límite planetaria", ["YSU (por defecto)", "MYNN 2.5"], help="MYNN suele representar mejor los vientos débiles nocturnos.")
    d03 = a2.checkbox("Tercer dominio d03 de 2 km (anidado en d02, centrado en el proyecto)", value=False,
                      help="Resuelve mejor el relieve en terreno complejo; la corrida tarda varias veces más. "
                           "Sin cúmulos ni nudging en d03; MMIF y la validación leen d03.")
    d03_n = 37
    if d03:
        from meteo.wrf import revisar_d03
        d03_n = int(a2.number_input("Puntos de d03 por lado (e_we = e_sn)", 13, 133, 37, step=3,
                                    help="(n − 1) debe ser múltiplo de 3; 37 puntos = 72 km de lado."))
        err = revisar_d03(d03_n)
        if err: a2.error(err)
        else: a2.caption(f"d03: {d03_n} × {d03_n} puntos, {2 * (d03_n - 1)} km de lado.")
    st.markdown("**Corrección del viento por relieve no resuelto** (topo_wind, Jiménez y Dudhia, 2012)" +
                (" — solo funciona con YSU" if pbl.startswith("MYNN") else ""))
    t1, t2, t3 = st.columns(3)
    tw = [t1.checkbox("en d01 (18 km)", False, disabled=pbl.startswith("MYNN")),
          t2.checkbox("en d02 (6 km)", False, disabled=pbl.startswith("MYNN")),
          t3.checkbox("en d03 (2 km)", False, disabled=pbl.startswith("MYNN") or not d03)]
    topo = any(tw)
    MESES_N = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]
    sel = st.multiselect("Meses a simular", MESES_N, default=MESES_N, help="Para una prueba rápida, deje solo un mes (por ejemplo enero).")
    meses = [MESES_N.index(m) + 1 for m in sel] or list(range(1, 13))
    if len(meses) < 12:
        st.info(f"Prueba de configuración: se simulan {len(meses)} mes(es). Los archivos .SFC/.PFL cubrirán solo ese periodo.")

st.markdown("##### Coberturas de la tierra (opcional, recomendado)")
st.caption("Capa CORINE Land Cover del proyecto (shapefile en .zip o GeoPackage) con el código de cobertura nivel 3 (p. ej. 231). "
           "Mejora la rugosidad y el albedo. Sin ella se usa el uso del suelo de WRF (6 km).")
arch = st.file_uploader("Capa de coberturas", type=["zip", "gpkg"])
campo = ""
if arch:
    import geopandas as gpd
    tmp = tempfile.mkdtemp(); ruta = os.path.join(tmp, arch.name); open(ruta, "wb").write(arch.getbuffer())
    if ruta.endswith(".zip"):
        zipfile.ZipFile(ruta).extractall(tmp)
        shp = [os.path.join(r, f) for r, _, fs in os.walk(tmp) for f in fs if f.lower().endswith(".shp")]
        ruta = shp[0] if shp else ruta
    try:
        g = gpd.read_file(ruta, rows=50)
        cands = [c for c in g.columns if c != "geometry"]
        sug = next((c for c in cands if c.upper() in ("N3_COBERT", "NOMENCLAT", "CODIGO", "COD_N3", "N3")), cands[0])
        campo = st.selectbox("Campo con el código CORINE", cands, index=cands.index(sug))
        st.caption(f"Ejemplos de valores: {', '.join(map(str, g[campo].dropna().astype(str).unique()[:8]))}")
    except Exception as ex:
        st.error(f"No se pudo leer la capa: {ex}"); arch = None

st.divider()
if not CDSAPI_RC.exists():
    st.warning("Antes de correr guarda tu clave de Copernicus en **Configuración**.")
puede = bool(nombre.strip()) and dentro and CDSAPI_RC.exists() and not (d03 and revisar_d03(d03_n))
if st.button("▶  Correr", type="primary", disabled=not puede, use_container_width=True):
    p = Proyecto(nombre=nombre.strip(), lat=float(lat), lon=float(lon), anio=int(anio), nucleos=int(nucleos),
                 validar=bool(validar), radio_km=float(radio), pbl="mynn" if pbl.startswith("MYNN") else "ysu",
                 topo_wind=int(bool(topo) and not pbl.startswith("MYNN")), meses=meses,
                 topo_wind_dom=[int(x and not pbl.startswith("MYNN")) for x in tw[:3 if d03 else 2]], d03=bool(d03), d03_celdas=int(d03_n),
                 pais=reg["pais"], tz=reg["tz"], utc=reg["utc"], epsg=reg["epsg"])
    p.id = nuevo_id(p.nombre, p.anio); p.carpeta.mkdir(parents=True)
    if arch:
        import geopandas as gpd
        dest = p.carpeta / "coberturas.gpkg"; gpd.read_file(ruta)[[campo, "geometry"]].to_file(dest)
        p.cobertura, p.campo_cobertura = str(dest), campo
    if obs_arch:
        dest_o = p.carpeta / "datos_propios.csv"; dest_o.write_bytes(obs_arch.getbuffer())
        p.obs_propias, p.obs_hora = str(dest_o), obs_hora
    p.guardar(); escribir_estado(p, leer_estado(p))
    st.success(f"Proyecto **{p.nombre}** en cola. Sigue el avance en la página Proyectos.")
    st.balloons()
