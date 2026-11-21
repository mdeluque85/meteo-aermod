# =====================================================================
#  Imagen de meteo-aermod: WRF 4.6.1 + WPS 4.6.0 + MMIF 4.1.1 + AERMET 24142 + app
#  MPI: Open MPI (el MPICH 4.2 de Ubuntu 24.04 lanza copias independientes de 1 proceso en lugar de repartir el dominio).
#  Ubuntu 24.04 trae GCC 13 por defecto, la versión con la que WRF/WPS compilan
#  sin los arreglos que exigen GCC 14/15.
#  Construcción: la hace INICIAR.bat la primera vez (1 a 2 horas).
# =====================================================================
FROM ubuntu:24.04

ARG NJ=4
ENV DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    BASE=/opt/meteo \
    NETCDF=/opt/meteo/netcdf \
    NETCDF_classic=1 \
    WRFIO_NCD_LARGE_FILE_SUPPORT=1 \
    OMPI_ALLOW_RUN_AS_ROOT=1 \
    OMPI_ALLOW_RUN_AS_ROOT_CONFIRM=1 \
    OMPI_MCA_btl_vader_single_copy_mechanism=none \
    OMPI_MCA_rmaps_base_oversubscribe=1

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential gfortran m4 csh tcsh perl git wget curl file ca-certificates \
        libnetcdf-dev libnetcdff-dev netcdf-bin libhdf5-dev openmpi-bin libopenmpi-dev \
        python3 python3-venv python3-pip libgdal-dev gdal-bin \
    && rm -rf /var/lib/apt/lists/*

COPY docker/compilar_modelos.sh /opt/meteo/compilar_modelos.sh
COPY terceros /opt/meteo/terceros
RUN bash /opt/meteo/compilar_modelos.sh "$NJ"

COPY requirements.txt /opt/meteo/requirements.txt
RUN python3 -m venv /opt/meteo/venv \
    && /opt/meteo/venv/bin/pip install --no-cache-dir --upgrade pip \
    && /opt/meteo/venv/bin/pip install --no-cache-dir -r /opt/meteo/requirements.txt

COPY meteo /opt/meteo/app/meteo
COPY app /opt/meteo/app/app
COPY .streamlit /opt/meteo/app/.streamlit
ENV PATH=/opt/meteo/venv/bin:$PATH \
    PYTHONPATH=/opt/meteo/app \
    WRF_DIR=/opt/meteo/WRF \
    WPS_DIR=/opt/meteo/WPS \
    MMIF_EXE=/opt/meteo/bin/mmif \
    AERMET_EXE=/opt/meteo/bin/aermet \
    METEO_DATOS=/datos \
    METEO_PROYECTOS=/proyectos \
    CDSAPI_RC=/config/.cdsapirc
WORKDIR /opt/meteo/app
EXPOSE 8501
CMD ["streamlit", "run", "app/Inicio.py", "--server.port=8501", "--server.address=0.0.0.0", "--browser.gatherUsageStats=false"]
