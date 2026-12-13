# meteo-aermod

**Meteorología para AERMOD en Latinoamérica y el Caribe, sin línea de comandos.**
Desarrollada por SERUANS ENVIRONMENT S.A.S. Repositorio público: https://github.com/mdeluque85/meteo-aermod. Manual de usuario (ejemplo para Argentina) en el anexo del artículo.

Se abre en el navegador, se escriben el nombre y las coordenadas del proyecto, se le da **Correr** y entrega el año
meteorológico listo para AERMOD (`.SFC` y `.PFL`), con gráficas, validación con estaciones (IDEAM en Colombia, NOAA GHCNh en los demás países, y datos propios del usuario) e informe en Word.

```
ERA5 ─► WRF 4.6.1 (18 km / 6 km) ─► MMIF 4.1.1 ─► AERMET 24142 ─► .SFC + .PFL para AERMOD
                                        ▲
              coberturas CORINE ─► parámetros de superficie (método AERSURFACE)
```

## Qué necesita el equipo

| Requisito | Detalle |
|---|---|
| Windows 10/11, Linux o macOS | En Windows con **Docker Desktop** (usa WSL2 por debajo) |
| Procesador | 6 núcleos o más recomendados; un año tarda de 1 a 4 días según los núcleos |
| Memoria | 16 GB o más |
| Disco | 60 GB libres por proyecto (ERA5 ~25 GB, se comparte entre proyectos cercanos del mismo año; WRF ~15 GB) |
| Cuenta de Copernicus | Gratuita, para descargar ERA5 ([cds.climate.copernicus.eu](https://cds.climate.copernicus.eu)) |

## Instalación (una sola vez)

1. Instala **Docker Desktop** y ábrelo hasta que diga *Engine running*.
2. Descarga este repositorio (botón verde *Code* → *Download ZIP*) y descomprímelo, por ejemplo en `D:\meteo-aermod`.
3. Doble clic en **`INICIAR.bat`**. La primera vez compila WRF, WPS, MMIF y AERMET dentro de Docker (1 a 2 horas).
4. Se abre el navegador en `http://localhost:8501`.
5. En **Configuración** pega tu *API Token* de Copernicus.

Las siguientes veces, `INICIAR.bat` abre la app en segundos. `DETENER.bat` la apaga.

## Uso

1. **Nuevo proyecto**
   - Nombre del proyecto.
   - Coordenadas geográficas, planas CTM12 (Colombia) o UTM. La app detecta el país, la zona horaria (hora estándar local) y el sistema de coordenadas planas.
   - Año a modelar y núcleos del equipo.
   - Validación con estaciones (sí/no) y radio de búsqueda: IDEAM en Colombia (60 km por defecto) y NOAA GHCNh en los demás países (aeropuertos y estaciones sinópticas; 100 km por defecto). En Colombia, si el IDEAM no tiene estaciones en el radio, se usa GHCNh.
   - Opcional: CSV con datos horarios propios (estación del proyecto o datos comprados al servicio nacional); hay plantilla en la app.
   - Opcional: capa de coberturas CORINE del proyecto (`.zip` con shapefile o `.gpkg`) y el campo con el código N3.
2. **Correr**. El proyecto entra en cola y corre en segundo plano.
3. **Proyectos** muestra el avance por etapa. Se puede cerrar el navegador o apagar el equipo: al iniciar de nuevo, sigue donde iba.
4. Al terminar, **Descargar resultados** entrega un `.zip`.

## Qué entrega

Un archivo `NOMBRE_AÑO_meteorologia_AERMOD.zip` organizado como el anexo del modelo de Santo Tomás:

| Carpeta | Archivos |
|---|---|
| `1. Informe` | `Informe_meteorologico_XXXX.docx`: WRF, MMIF y AERMET, parámetros de superficie por sector, caracterización del año y validación, con todas las gráficas y mapas |
| `2. Meteorologia AERMOD` | `XXXX_aermet.SFC` y `.PFL` (SURFFILE / PROFFILE de AERMOD), `AERSFC.DAT`, `caracteristicas_superficie.csv`, `resumen_superficie.json`, `serie_horaria_WRF_AAAA.csv`, `mmif.log`, `aermet.log` y reportes de AERMET (`.ER1`) |
| `3. Configuracion de los modelos` | `namelist.wps`, `namelist.input`, `mmif.inp` y archivo de control de AERMET (`.IN1`) |
| `4. Graficas` | Precipitación, temperatura, rosa anual, rosas mensuales, rosas por periodo del día, velocidad del viento, radiación, capa de mezcla y estabilidad |
| `5. Validacion meteorologia` | `Validacion_WRF_<IDEAM|GHCNh>_AAAA.xlsx` (sesgo, error, RMSE, IOA, criterios de terreno simple y complejo), `pares_*.csv` observado-simulado, `estaciones_validacion.json`, ciclo diurno, rosas observada y simulada y sesgo mensual |
| `6. Mapas` | En formato de plancha: punto de extracción WRF, dominios WRF, coberturas usadas en la superficie (radio de 1 km, 12 sectores y área de 10 × 10 km) y estaciones de validación |
| `LEEME.txt` | Descripción de cada archivo |

Los `wrfout` (varios GB) no van en el ZIP; quedan en `proyectos/` por si hay que extraer otro punto.

## Configuración técnica

- **WRF 4.6.1**: d01 18 km (91 × 91) y d02 6 km (55 × 55) centrados en el proyecto; 45 niveles; Thompson, RRTMG, YSU,
  MM5 revisada, Noah, Grell-Freitas; uso del suelo CGLC-MODIS-LCZ; nudging a ERA5 solo en d01 fuera de la capa límite.
  El año se corre en 12 periodos mensuales con 24 h de arranque.
- **MMIF 4.1.1** en la celda del proyecto, en hora estándar local del punto (UTC-5 en Colombia y Perú, UTC-3 en Brasil y Argentina, etc.), altura de mezcla calculada por AERMET.
- **Superficie**: método AERSURFACE (EPA v24142). Rugosidad en 12 sectores de 30° en 1 km; albedo y Bowen en 10 × 10 km.
  Temporada seca diciembre-marzo (vegetación latente) y lluviosa el resto del año.
  Equivalencias CORINE Colombia → clases de AERSURFACE en `meteo/superficie.py`.
- **Validación**: en Colombia, estaciones automáticas del IDEAM de datos.gov.co (descarga mes a mes, horas en UTC convertidas a hora local). En los demás países, NOAA GHCNh (`meteo/ghcnh.py`): reportes horarios de aeropuertos y estaciones sinópticas, con control de calidad de NCEI y actualización diaria; reemplazó a NOAA ISD, que NCEI dejó de publicar. Se descartan los datos marcados como sospechosos o erróneos y, si hay varios reportes en una hora, se toma el más cercano a la hora en punto. Temperatura, humedad, velocidad y dirección del viento.
- **Temporadas de superficie**: en el trópico, vegetación latente en los meses con menos de 60 mm de lluvia según el WRF; fuera del trópico, en los tres meses de invierno.
- **Proyección de WRF**: Mercator si |latitud| ≤ 20°, Lambert conforme fuera de esa franja.
- **Límites de países y estados**: Natural Earth (dominio público).

## Estructura

```
INICIAR.bat / DETENER.bat / iniciar.sh   lanzadores
docker-compose.yml                        app (navegador) + trabajador (corre los modelos)
docker/                                   imagen y compilación de WRF, WPS, MMIF y AERMET
terceros/                                 código fuente de MMIF y AERMET (EPA, dominio público)
meteo/                                    flujo: wrf.py, superficie.py, mmif_aermet.py, validacion.py, graficas.py, mapas.py, informe.py
app/                                      interfaz (Streamlit)
tests/                                    pruebas
proyectos/ datos/ config/                 se crean al usar la app (no se suben a GitHub)
```

## Créditos y licencias

WRF y WPS (NCAR/UCAR), MMIF (EPA/Ramboll) y AERMET (US EPA) son software de dominio público o de libre uso y se incluyen
o se descargan con sus créditos. ERA5 se descarga con la licencia de Copernicus de cada usuario. Las imágenes satelitales de los mapas son de Esri World Imagery
(se requiere internet al generar los mapas).
El código propio de meteo-aermod es propiedad de SERUANS ENVIRONMENT S.A.S.
