"""Las pruebas escriben en una carpeta runtime/ temporal, nunca en la real.

Sin esto, las conversaciones simuladas de las pruebas quedaban en runtime/turnos.jsonl y
runtime/reportes.jsonl, y el monitoreo las contaba como uso real. Cada archivo de prueba lo
importa ANTES que config.py (que lee OBV_RUNTIME una sola vez, al importarse).
"""
import atexit
import os
import shutil
import tempfile

if not os.environ.get('OBV_RUNTIME'):
    _dir = tempfile.mkdtemp(prefix='obv_pruebas_')
    os.environ['OBV_RUNTIME'] = _dir
    atexit.register(shutil.rmtree, _dir, True)
