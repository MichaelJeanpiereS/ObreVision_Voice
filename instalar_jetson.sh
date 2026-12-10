#!/usr/bin/env bash
# ObreVision Voice — instalador para Jetson Orin Nano (JetPack 7, Ubuntu 24.04, Python 3.12).
#   bash instalar_jetson.sh            instala todo (necesita Internet una vez)
#   bash instalar_jetson.sh --cpu      llama.cpp sin CUDA (más rápido de instalar)
# Si ya copiaste la carpeta modelos/ desde Windows, no se vuelven a descargar.
set -euo pipefail
cd "$(dirname "$0")"
RAIZ="$PWD"; CPU=0; [[ "${1:-}" == "--cpu" ]] && CPU=1
ok(){ printf '\033[32m[OK]\033[0m %s\n' "$*"; }; av(){ printf '\033[33m[AVISO]\033[0m %s\n' "$*"; }; paso(){ printf '\n\033[36m== %s ==\033[0m\n' "$*"; }

paso "1/6 Paquetes del sistema"
sudo apt-get update -qq
sudo apt-get install -y -qq python3-venv python3-dev python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-webkit2-4.1 \
  build-essential cmake ninja-build pkg-config libportaudio2 portaudio19-dev alsa-utils espeak-ng libopenblas-dev curl >/dev/null
ok "paquetes"

paso "2/6 Entorno virtual"
# --system-site-packages: pywebview usa el GTK/WebKit del sistema (python3-gi).
[[ -x .venv/bin/python ]] || python3 -m venv --system-site-packages .venv
PY="$RAIZ/.venv/bin/python"
"$PY" -m pip install -q --upgrade pip wheel
ok "$("$PY" --version)"

paso "3/6 Librerías"
"$PY" -m pip install -q -r requirements.txt || { av "Alguna librería falló; se reintenta una por una"; while read -r l; do [[ "$l" =~ ^[a-z] ]] && "$PY" -m pip install -q "$l" || true; done < requirements.txt; }
"$PY" -m pip install -q "pywebview>=5,<7" || av "pywebview no se instaló: se usará el navegador"
ok "librerías"

paso "4/6 llama.cpp (modelo de lenguaje)"
if [[ $CPU -eq 0 && -x /usr/local/cuda/bin/nvcc ]]; then
  export PATH=/usr/local/cuda/bin:$PATH CUDACXX=/usr/local/cuda/bin/nvcc
  echo "Compilando con CUDA para la GPU Orin (sm_87). Tarda 15-30 minutos; no cierres la terminal."
  if CMAKE_ARGS="-DGGML_CUDA=on -DCMAKE_CUDA_ARCHITECTURES=87" FORCE_CMAKE=1 MAX_JOBS=4 \
       "$PY" -m pip install --no-cache-dir --no-binary llama-cpp-python llama-cpp-python; then
    ok "llama.cpp con CUDA"
  else
    av "La compilación CUDA falló: se instala la versión CPU"; CPU=1
  fi
else
  [[ $CPU -eq 0 ]] && av "No encuentro nvcc (CUDA): se instala la versión CPU"; CPU=1
fi
if [[ $CPU -eq 1 ]]; then
  CMAKE_ARGS="-DGGML_BLAS=ON -DGGML_BLAS_VENDOR=OpenBLAS" "$PY" -m pip install --no-cache-dir llama-cpp-python \
    && ok "llama.cpp CPU" || av "llama.cpp no se instaló: Quibar responderá con plantillas y extractos"
  # En CPU no se piden capas a la GPU.
  mkdir -p datos; "$PY" - <<'PYEOF'
import json, pathlib
p = pathlib.Path('datos/config.json'); c = json.loads(p.read_text()) if p.is_file() else {}
c['llm_capas_gpu'] = 0; p.write_text(json.dumps(c, indent=1))
PYEOF
fi

paso "5/6 Modelos"
"$PY" descargar_modelos.py || av "Faltan modelos: vuelve a ejecutar para reanudar, o copia modelos/ desde Windows"

paso "6/6 Revisión"
"$PY" iniciar.py --diagnostico || true

cat > "$RAIZ/iniciar_voice.sh" <<SH
#!/usr/bin/env bash
cd "$RAIZ"
# WebKitGTK con aceleración (ver obrevision-rendimiento); "compat" si la ventana sale en blanco.
export WEBKIT_DISABLE_COMPOSITING_MODE=\${WEBKIT_DISABLE_COMPOSITING_MODE:-0}
exec "$PY" iniciar.py "\$@"
SH
chmod +x "$RAIZ/iniciar_voice.sh"
mkdir -p "$HOME/.local/share/applications"
cat > "$HOME/.local/share/applications/obrevision-voice.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=ObreVision Voice (Quibar)
Exec=$RAIZ/iniciar_voice.sh
Icon=$RAIZ/interfaz/img/logo_obrevision.png
Terminal=false
Categories=Education;
DESK
printf '\n\033[32mListo.\033[0m Abre "ObreVision Voice (Quibar)" desde el menú, o:  %s/iniciar_voice.sh\n' "$RAIZ"
echo "Para ver el uso de GPU mientras responde:  sudo tegrastats"
