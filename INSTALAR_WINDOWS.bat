@echo off
rem ============================================================================
rem  ObreVision Voice - Instalador para Windows
rem  Se vuelve a abrir dentro de "cmd /k": la ventana NUNCA se cierra sola,
rem  asi siempre se ve el ultimo mensaje si algo falla.
rem ============================================================================
if not defined OBV_DENTRO (
  set "OBV_DENTRO=1"
  cmd /k call "%~f0" %*
  exit /b
)
setlocal EnableExtensions
title ObreVision Voice - Instalador Windows
cd /d "%~dp0"
echo.
echo  ===============================================================
echo   ObreVision Voice  -  Instalador para Windows
echo  ===============================================================
echo   Carpeta: %CD%
echo   Necesita Internet una vez (unos 1,6 GB entre librerias y modelos).
echo   Opcional:  INSTALAR_WINDOWS.bat cuda   (usa la GPU NVIDIA)
echo.

rem --- 0. El ZIP tiene que estar descomprimido ---
if not exist "requirements.txt" (
  echo [ERROR] No encuentro los archivos de ObreVision Voice en esta carpeta.
  echo         Descomprime el ZIP primero: clic derecho sobre el ZIP, "Extraer todo",
  echo         y ejecuta el instalador desde la carpeta extraida, no desde dentro del ZIP.
  goto fin
)

rem --- 1. Python 3.11 (o 3.12) ---
where py >nul 2>nul
if errorlevel 1 (
  echo [ERROR] No encuentro el lanzador "py" de Python.
  echo         Instala Python 3.11 desde python.org y marca "Add python.exe to PATH".
  goto fin
)
set "PYV="
py -3.11 -c "import sys" >nul 2>nul
if not errorlevel 1 set "PYV=-3.11"
if not defined PYV (
  py -3.12 -c "import sys" >nul 2>nul
  if not errorlevel 1 set "PYV=-3.12"
)
if not defined PYV (
  echo [ERROR] No encuentro Python 3.11 ni 3.12. Versiones instaladas:
  py -0
  echo         Instala Python 3.11 desde python.org y marca "Add python.exe to PATH".
  goto fin
)
echo [OK] Python %PYV%

rem --- 2. Entorno virtual ---
if not exist ".venv\Scripts\python.exe" (
  echo [1/5] Creando entorno virtual .venv ...
  py %PYV% -m venv .venv
  if errorlevel 1 (
    echo [ERROR] No pude crear el entorno virtual .venv
    goto fin
  )
) else (
  echo [1/5] Entorno virtual .venv ya existe.
)
set "PY=%CD%\.venv\Scripts\python.exe"
"%PY%" -m pip install --upgrade pip wheel

rem --- 3. Librerias ---
echo.
echo [2/5] Instalando librerias (Flask, Whisper.cpp, Piper, Vosk, MySQL, ventana)...
"%PY%" -m pip install -r requirements.txt
if errorlevel 1 (
  echo [ERROR] Fallo la instalacion de librerias. Revisa la conexion a Internet
  echo         y copia el mensaje de error de arriba.
  goto fin
)
"%PY%" -m pip install "pywebview>=5,<7"
if errorlevel 1 echo [AVISO] pywebview no se instalo: se abrira en el navegador.

rem --- 4. Motor del modelo de lenguaje: llama-server OFICIAL de llama.cpp ---
rem   (el paquete llama-cpp-python para Windows usa AVX-512 y falla con 0xc000001d en
rem    procesadores sin esa extension; el oficial elige solo la version para tu procesador)
echo.
echo [3/5] Descargando el motor del modelo de lenguaje (llama.cpp oficial)...
if /I "%~1"=="cuda" (
  "%PY%" descargar_motor.py --cuda
  if errorlevel 1 (
    echo [AVISO] La version para GPU fallo. Se descarga la de CPU.
    "%PY%" descargar_motor.py
  )
) else (
  "%PY%" descargar_motor.py
)
if errorlevel 1 echo [AVISO] No se pudo descargar el motor: Quibar respondera con frases fijas.

rem --- 5. Modelos ---
echo.
echo [4/5] Descargando modelos (Whisper Base, Qwen2.5-1.5B, voz Piper)...
"%PY%" descargar_modelos.py
if errorlevel 1 echo [AVISO] Faltan modelos. Vuelve a ejecutar este instalador para reanudar.

rem --- 6. Revision y accesos ---
echo.
echo [5/5] Revision final...
"%PY%" iniciar.py --diagnostico

> "INICIAR_VOICE.bat" echo @echo off
>> "INICIAR_VOICE.bat" echo cd /d "%%~dp0"
>> "INICIAR_VOICE.bat" echo start "" ".venv\Scripts\pythonw.exe" iniciar.py %%*
> "INICIAR_VOICE_NAVEGADOR.bat" echo @echo off
>> "INICIAR_VOICE_NAVEGADOR.bat" echo cd /d "%%~dp0"
>> "INICIAR_VOICE_NAVEGADOR.bat" echo ".venv\Scripts\python.exe" iniciar.py --navegador
>> "INICIAR_VOICE_NAVEGADOR.bat" echo pause

echo.
echo  ===============================================================
echo   Listo. Abre ObreVision Voice con  INICIAR_VOICE.bat
echo   (INICIAR_VOICE_NAVEGADOR.bat lo abre en el navegador con la consola visible)
echo  ===============================================================

:fin
echo.
echo  Puedes cerrar esta ventana.
endlocal
exit /b
