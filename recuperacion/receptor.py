"""Receptor de documentos del asistente: MySQL -> este equipo.

Cada minuto busca documentos pendientes para este equipo, verifica su huella SHA-256, los guarda
en datos/conocimiento/ y confirma. Cuando todos los equipos confirmaron una versión, vacía el
texto en la base: la información queda guardada solo en los equipos (sql/001_documentos_asistente.sql).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
import uuid
from pathlib import Path

from config import RUNTIME
from .documentos import RAIZ
from .fichas import credenciales_mysql

log = logging.getLogger('obv.receptor')
INTERVALO_S = 60

SQL_PENDIENTES = """SELECT d.id_documento, d.id_especie, d.titulo, d.fuente, d.version, d.operacion, d.sha256, d.contenido
  FROM asistente_documentos_destinos x JOIN asistente_documentos d ON d.id_documento = x.id_documento
  WHERE x.id_dispositivo = %s AND x.estado = 'pendiente' AND x.version = d.version
  ORDER BY d.id_documento LIMIT 20"""
SQL_CONFIRMAR = """UPDATE asistente_documentos_destinos SET estado=%s, intentos=intentos+1, confirmado_en=IF(%s='aplicado', NOW(), NULL),
  ultimo_error=%s WHERE id_documento=%s AND id_dispositivo=%s AND version=%s"""
# Vacía el texto solo cuando ningún equipo de esa versión sigue pendiente.
SQL_VACIAR = """UPDATE asistente_documentos d SET d.contenido = NULL
  WHERE d.id_documento=%s AND d.version=%s AND d.contenido IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM asistente_documentos_destinos x WHERE x.id_documento=d.id_documento AND x.version=d.version AND x.estado<>'aplicado')"""


def ruta_local(id_documento: int, id_especie) -> Path:
    if id_especie:
        return RAIZ / 'especies' / str(int(id_especie)) / f'doc_{int(id_documento)}.md'
    return RAIZ / 'general' / f'doc_{int(id_documento)}.md'


def escribir_atomico(ruta: Path, texto: str):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix('.tmp')
    tmp.write_text(texto, encoding='utf-8')
    os.replace(tmp, ruta)


def uuid_panel() -> str | None:
    """Identificador del panel interactivo vecino (el mismo equipo). None si Quibar corre suelto.

    Quibar NO se registra como un equipo nuevo: ObreGestor espera que cada equipo interactivo activo
    confirme cada transferencia, y un equipo extra dejaría esas transferencias pendientes para siempre."""
    p = Path(__file__).resolve().parents[2] / 'panel_interactivo' / 'runtime' / 'configuracion' / 'uuid_instalacion.txt'
    try:
        return str(uuid.UUID(p.read_text('ascii').strip()))
    except (OSError, ValueError):
        return None


SQL_PUBLICADOS = """SELECT id_documento, id_especie, titulo, fuente, version, operacion, sha256, contenido
  FROM asistente_documentos WHERE contenido IS NOT NULL OR operacion='eliminar' ORDER BY id_documento"""


class Receptor:
    def __init__(self, al_cambiar=lambda: None):
        self.al_cambiar = al_cambiar
        self.id_dispositivo = None
        self.estado = {'conectado': False, 'recibidos': 0, 'ultimo': None, 'error': ''}
        self._parar = threading.Event()

    def _dispositivo(self, cur) -> int | None:
        uid = uuid_panel()
        if not uid:
            return None
        cur.execute("SELECT id_dispositivo, activo FROM dispositivos WHERE uuid_instalacion=%s AND tipo_sistema='sistema_2_interactivo'", (uid,))
        fila = cur.fetchone()
        return int(fila['id_dispositivo']) if fila and fila['activo'] else None

    def _guardar(self, d) -> None:
        destino = ruta_local(d['id_documento'], d['id_especie'])
        if d['operacion'] == 'eliminar':
            destino.unlink(missing_ok=True)
            return
        texto = d['contenido']
        if texto is None:
            raise ValueError('el texto ya no está en la base')
        if d['sha256'] and hashlib.sha256(texto.encode('utf-8')).hexdigest() != d['sha256']:
            raise ValueError('huella SHA-256 distinta')
        cabecera = f"---\ntitulo: {d['titulo']}\nfuente: {d['fuente'] or ''}\nversion: {d['version']}\n---\n"
        escribir_atomico(destino, cabecera + texto)

    def _versiones_locales(self) -> dict:
        try:
            return json.loads((RUNTIME / 'documentos_versiones.json').read_text('utf-8'))
        except (OSError, ValueError):
            return {}

    def _ciclo_sin_registro(self, cur) -> int:
        """Quibar suelto (sin panel al lado): lee lo publicado, sin confirmar ni vaciar nada."""
        vistas = self._versiones_locales()
        cur.execute(SQL_PUBLICADOS)
        aplicados = 0
        for d in cur.fetchall():
            if vistas.get(str(d['id_documento'])) == d['version']:
                continue
            try:
                self._guardar(d)
                vistas[str(d['id_documento'])] = d['version']
                aplicados += 1
            except Exception as exc:  # noqa: BLE001
                log.info('Documento %s no aplicado: %s', d['id_documento'], exc)
        RUNTIME.mkdir(parents=True, exist_ok=True)
        (RUNTIME / 'documentos_versiones.json').write_text(json.dumps(vistas), encoding='utf-8')
        return aplicados

    def ciclo(self) -> int:
        """Una pasada: devuelve cuántos documentos se aplicaron."""
        cred = credenciales_mysql()
        if not cred:
            self.estado.update(conectado=False, error='sin credenciales MySQL')
            return 0
        import mysql.connector
        aplicados = 0
        with mysql.connector.connect(**cred, connection_timeout=5, use_pure=True) as cn:
            cur = cn.cursor(dictionary=True)
            if self.id_dispositivo is None:
                self.id_dispositivo = self._dispositivo(cur)
            if self.id_dispositivo is None:
                aplicados = self._ciclo_sin_registro(cur)
                self.estado['modo'] = 'solo lectura (sin panel interactivo al lado)'
            else:
                self.estado['modo'] = f'equipo #{self.id_dispositivo}'
                cur.execute(SQL_PENDIENTES, (self.id_dispositivo,))
                for d in cur.fetchall():
                    error = None
                    try:
                        self._guardar(d)
                        aplicados += 1
                    except Exception as exc:  # noqa: BLE001
                        error = f'{type(exc).__name__}: {exc}'[:290]
                    estado = 'error' if error else 'aplicado'
                    cur.execute(SQL_CONFIRMAR, (estado, estado, error, d['id_documento'], self.id_dispositivo, d['version']))
                    if not error:
                        cur.execute(SQL_VACIAR, (d['id_documento'], d['version']))
                    cn.commit()
        self.estado.update(conectado=True, error='', ultimo=time.strftime('%H:%M:%S'))
        self.estado['recibidos'] += aplicados
        return aplicados

    def iniciar(self):
        def trabajo():
            while not self._parar.is_set():
                try:
                    if self.ciclo():
                        self.al_cambiar()
                except Exception as exc:  # noqa: BLE001
                    self.estado.update(conectado=False, error=f'{type(exc).__name__}')
                    log.info('Receptor sin conexión: %s', exc)
                self._parar.wait(INTERVALO_S)
        threading.Thread(target=trabajo, name='receptor-documentos', daemon=True).start()

    def detener(self):
        self._parar.set()
