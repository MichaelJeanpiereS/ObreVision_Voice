"""Fichas de especies: MySQL de solo lectura con copia local para funcionar sin conexión.

Solo consultas parametrizadas y fijas: el modelo de lenguaje nunca escribe SQL.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path

from config import CFG, DATOS, contenido_dir

log = logging.getLogger('obv.fichas')
CACHE = DATOS / 'catalogo' / 'fichas.json'
MIN_TEXTO = 15   # textos más cortos se consideran vacíos (p. ej. datos de prueba)
CAMPOS_TEXTO = ('descripcion', 'habitat', 'alimentacion', 'estado_conservacion', 'dato_curioso')

SQL_ESPECIES = """SELECT id_especie, id_categoria, nombre_comun, nombre_cientifico, descripcion, habitat,
  alimentacion, estado_conservacion, actividad, tipo_presencia, dato_curioso, visible, estado_registro
  FROM especies WHERE visible=1 AND estado_registro='activo' ORDER BY id_especie"""
SQL_CATEGORIAS = "SELECT id_categoria, nombre_categoria, descripcion, visible FROM categorias_aves WHERE visible=1"
SQL_IMAGENES = """SELECT id_especie, tipo_imagen, sexo, orden, es_principal, ruta_relativa FROM imagenes_especies
  WHERE activo=1 AND ruta_relativa IS NOT NULL ORDER BY id_especie, tipo_imagen, es_principal DESC, orden"""


def credenciales_mysql() -> dict | None:
    """Usa las credenciales del panel interactivo si está al lado; si no, las de config/entorno."""
    try:
        import importlib.util
        archivo = Path(__file__).resolve().parents[2] / 'panel_interactivo' / 'app' / 'secure_config.py'
        if archivo.is_file():
            # Se carga por ruta para no chocar con otros módulos llamados "app".
            spec = importlib.util.spec_from_file_location('obv_panel_secure_config', archivo)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            s = mod.mysql_settings('interactivo')
            if s and s.get('user'):
                return s
    except Exception:  # noqa: BLE001
        pass
    if CFG['mysql_usuario']:
        return {'host': CFG['mysql_host'], 'port': int(CFG['mysql_puerto']), 'database': CFG['mysql_base'],
                'user': CFG['mysql_usuario'], 'password': CFG['mysql_clave']}
    return None


def _limpiar(e: dict) -> dict:
    for c in CAMPOS_TEXTO:
        v = (e.get(c) or '').strip()
        e[c] = v if len(v) >= MIN_TEXTO or (c == 'estado_conservacion' and len(v) >= 2) else ''
    return e


class Fichas:
    def __init__(self):
        self._lock = threading.Lock()
        self.especies: dict[int, dict] = {}
        self.categorias: dict[int, dict] = {}
        self.imagenes: dict[int, list[str]] = {}
        self.origen = 'ninguno'
        self.actualizado = 0.0
        self.cargar_local()

    # ------------------------------------------------------------- local
    def cargar_local(self):
        datos = None
        if CACHE.is_file():
            try:
                datos = json.loads(CACHE.read_text(encoding='utf-8'))
            except ValueError:
                datos = None
        cat_panel = contenido_dir() / 'catalogo_local.json'
        panel = None
        if cat_panel.is_file():
            try:
                panel = json.loads(cat_panel.read_text(encoding='utf-8'))
            except ValueError:
                panel = None
        if not datos and panel:
            datos = {'especies': panel.get('especies', []), 'categorias': panel.get('categorias', []), 'origen': 'catalogo_local'}
        if not datos:
            log.warning('Sin fichas locales.')
            return
        self._aplicar(datos.get('especies', []), datos.get('categorias', []),
                      datos.get('imagenes') or (panel or {}).get('imagenes', []), 'copia local (%s)' % datos.get('origen', 'fichas.json'))

    def _aplicar(self, especies, categorias, imagenes, origen):
        esp = {}
        for e in especies:
            if int(e.get('visible', 1) or 0) != 1 or (e.get('estado_registro') or 'activo') != 'activo':
                continue
            esp[int(e['id_especie'])] = _limpiar(dict(e))
        cats = {int(c['id_categoria']): c for c in categorias if int(c.get('visible', 1) or 0) == 1}
        imgs: dict[int, list[str]] = {}
        # Primero la imagen de ficha principal, luego las otras de ficha y al final los íconos.
        orden = sorted((i for i in imagenes if i.get('activo', 1) and i.get('ruta_relativa')),
                       key=lambda i: (int(i['id_especie']), i.get('tipo_imagen') != 'ficha',
                                      not i.get('es_principal'), int(i.get('orden') or 1)))
        for i in orden:
            imgs.setdefault(int(i['id_especie']), []).append(i['ruta_relativa'])
        with self._lock:
            self.especies, self.categorias = esp, cats
            if imgs:
                self.imagenes = imgs
            self.origen, self.actualizado = origen, time.time()

    # ------------------------------------------------------------- MySQL
    def actualizar_desde_mysql(self) -> bool:
        cred = credenciales_mysql()
        if not cred:
            return False
        try:
            import mysql.connector
            with mysql.connector.connect(**cred, connection_timeout=4, use_pure=True) as cn:
                cur = cn.cursor(dictionary=True)
                cur.execute('SET SESSION TRANSACTION READ ONLY')
                cur.execute(SQL_ESPECIES); especies = cur.fetchall()
                cur.execute(SQL_CATEGORIAS); categorias = cur.fetchall()
                cur.execute(SQL_IMAGENES); imagenes = [dict(r, activo=1) for r in cur.fetchall()]
        except Exception as exc:  # noqa: BLE001
            log.info('MySQL no disponible (%s): se usa la copia local.', type(exc).__name__)
            return False
        self._aplicar(especies, categorias, imagenes, 'MySQL')
        try:
            CACHE.write_text(json.dumps({'origen': 'MySQL ' + time.strftime('%Y-%m-%d %H:%M'), 'especies': especies,
                                         'categorias': categorias, 'imagenes': imagenes}, ensure_ascii=False, default=str, indent=1), encoding='utf-8')
        except OSError:
            pass
        return True

    # ------------------------------------------------------------- consultas
    def nombre(self, id_: int) -> str:
        return (self.especies.get(id_) or {}).get('nombre_comun', '')

    def imagen(self, id_: int) -> str:
        lista = self.imagenes.get(id_) or []
        return lista[0] if lista else ''

    def categoria(self, id_: int) -> str:
        e = self.especies.get(id_) or {}
        return (self.categorias.get(int(e.get('id_categoria') or 0)) or {}).get('nombre_categoria', '')

    def tiene_ficha(self, id_: int) -> bool:
        e = self.especies.get(id_) or {}
        return bool(e.get('descripcion') or e.get('habitat') or e.get('alimentacion'))
