#!/bin/bash
# =====================================================================
#  Compila WRF 4.6.1, WPS 4.6.0, MMIF 4.1.1 y AERMET 24142 dentro de la imagen.
#  Basado en el procedimiento probado para el EIA Mina Las Dunas (Santo Tomás).
# =====================================================================
set -euo pipefail
NJ=${1:-4}
BASE=/opt/meteo
mkdir -p "$BASE/bin" "$BASE/netcdf/include" "$BASE/netcdf/lib" "$BASE/netcdf/bin"
cd "$BASE"

# ---- NetCDF en una sola carpeta (WRF y WPS la buscan así) ----
for f in /usr/include/netcdf* /usr/include/typesizes.mod; do [ -e "$f" ] && ln -sf "$f" netcdf/include/; done
for f in /usr/lib/x86_64-linux-gnu/libnetcdf* /usr/lib/aarch64-linux-gnu/libnetcdf*; do [ -e "$f" ] && ln -sf "$f" netcdf/lib/; done
for f in nc-config nf-config ncdump ncgen; do [ -x "/usr/bin/$f" ] && ln -sf "/usr/bin/$f" netcdf/bin/; done
export NETCDF=$BASE/netcdf NETCDF_classic=1 WRFIO_NCD_LARGE_FILE_SUPPORT=1

# ---- WRF (opción 34: GNU gfortran/gcc, dmpar) ----
git clone --depth 1 --branch v4.6.1 --recurse-submodules https://github.com/wrf-model/WRF.git
cd WRF
printf '34\n1\n' | ./configure
# Open MPI: los envoltorios mpif90/mpicc no aceptan -f90= ni -cc= (opciones de MPICH)
sed -i -e 's/-f90=\$(SFC)//' -e 's/-cc=\$(SCC)//' configure.wrf
sed -i -e "s/^\(DM_FC[[:space:]]*=.*\)$/\1 -fno-lto/" -e "s/^\(DM_CC[[:space:]]*=.*\)$/\1 -fno-lto/" configure.wrf
./compile em_real -j "$NJ" > compile.log 2>&1 || true
for e in wrf.exe real.exe; do
    [ -x "main/$e" ] || { grep -iE -B2 -A3 "error|undefined" compile.log | tail -80; echo "ERROR: no se generó $e"; exit 1; }
    ldd "main/$e" | grep -q libmpi || { echo "ERROR: $e no quedó enlazado con MPI"; exit 1; }
done
cd "$BASE"

# ---- WPS (opción 1: gfortran serial, con librerías GRIB2) ----
export WRF_DIR=$BASE/WRF
git clone --depth 1 --branch v4.6.0 https://github.com/wrf-model/WPS.git
cd WPS
printf '1\n' | ./configure --build-grib2-libs
./compile > compile.log 2>&1 || true
for e in geogrid.exe ungrib.exe metgrid.exe; do
    [ -e "$e" ] || { grep -iE -B2 -A3 "error|undefined" compile.log | tail -80; echo "ERROR: no se generó $e"; exit 1; }
done
cd "$BASE"
# WPS enlaza objetos de WRF (frame/*.o); la limpieza va solo después de compilar WPS
find "$BASE/WRF" -name "*.o" -delete; find "$BASE/WRF" -name "*.f90" -path "*/phys/*" -delete || true

# ---- MMIF 4.1.1 (código fuente de la EPA incluido en terceros/mmif) ----
mkdir -p /tmp/mmif && cp terceros/mmif/* /tmp/mmif/ && cd /tmp/mmif
make -f makefile.linux FC=gfortran FFLAGS="-O2 -fno-lto -fallow-argument-mismatch" NETCDF=$BASE/netcdf HDF5=/usr > compilar.log 2>&1 \
    || { tail -40 compilar.log; exit 1; }
cp mmif "$BASE/bin/mmif"
cd "$BASE" && rm -rf /tmp/mmif

# ---- AERMET 24142 (código fuente de la EPA incluido en terceros/aermet) ----
mkdir -p /tmp/aermet && cp terceros/aermet/*.f90 /tmp/aermet/ && cd /tmp/aermet
for f in mod_file_units mod_main1 mod_upperair mod_surface mod_onsite mod_pbl \
         mod_read_input mod_reports mod_misc aermet; do
    gfortran -c -O2 -ffree-form -fno-lto $f.f90
done
gfortran -o "$BASE/bin/aermet" *.o
cd "$BASE" && rm -rf /tmp/aermet
echo "Modelos compilados: $(ls $BASE/bin) wrf.exe real.exe geogrid.exe ungrib.exe metgrid.exe"
