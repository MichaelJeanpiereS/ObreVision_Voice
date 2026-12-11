"""Orquestador de ObreVision Voice (contrato §2 y §4).

Estados: reposo -> escuchando -> transcribiendo -> interpretando -> (generando) -> hablando -> reposo.
'generando' solo aparece cuando la respuesta la redacta el modelo de lenguaje.
Una sola sesión activa (equipo de kiosco). El historial vive solo en memoria y se borra al
cerrar la sesión o tras CFG['inactividad_s'] sin uso. El micrófono está cerrado mientras Quibar habla.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
import uuid

from config import CFG, RUNTIME
import registro
from respuestas import Cerebro, Contexto, Respuesta
from audio import captura, token as tok
from stt import motor as stt
from tts import motor as tts
from generacion import plantillas as P
from nlu.intencion import es_ruido

log = logging.getLogger('obv.orquestador')
_ORACIONES = re.compile(r'(?<=[.!?…])\s+')
_OCUPADO = ('escuchando', 'transcribiendo', 'interpretando', 'generando', 'resolviendo')
PAUSA_TRAS_AUDIO_S = 0.4      # el parlante termina de sonar antes de abrir el micrófono


def _palabras(texto: str) -> list[str]:
    from nlu.normalizar import normalizar
    return [p for p in normalizar(texto).split() if len(p) > 2]


def es_eco(transcrito: str, dicho: str) -> bool:
    """True si lo transcrito es, en su mayoría, la propia voz de Quibar captada por el micrófono."""
    # Se comparan pares de palabras seguidas y solo en frases largas: un visitante que repite una oferta corta
    # ("quiero saber más de esta ave") no se confunde con el eco de una explicación completa.
    t, d = _palabras(transcrito), _palabras(dicho)
    if len(t) < 6 or len(d) < 6:
        return False
    pares_d = set(zip(d, d[1:]))
    pares_t = list(zip(t, t[1:]))
    return sum(p in pares_d for p in pares_t) / len(pares_t) >= 0.7

_emisor = lambda evento, datos: None   # api.emitir lo reemplaza


def conectar_emisor(fn):
    global _emisor
    _emisor = fn


def emitir(evento: str, **datos):
    try:
        _emisor(evento, datos)
    except Exception:  # noqa: BLE001
        log.exception('emitir')


class Sesion:
    def __init__(self, voz: bool, accesible: bool, hablar: bool = True):
        self.id = uuid.uuid4().hex
        self.voz = voz                # permiso de micrófono
        self.hablar = hablar or voz   # Quibar responde también en voz alta
        self.accesible = accesible
        self.ctx = Contexto()
        self.recorrido: list[dict] = []
        self.creada = self.uso = time.monotonic()
        self.token: str | None = None
        self.reintentos = 0          # "¿puedes repetirlo?" una sola vez seguida
        self.ultimo_dicho = ''       # lo último que dijo Quibar (para no responderse a sí mismo)
        self.cids: dict[str, dict] = {}   # envíos ya atendidos (id del cliente -> respuesta): no se duplican
        self.ultimo_texto = ('', 0.0)     # mismo texto repetido en < 2 s sin id: doble envío


class Orquestador:
    def __init__(self, cerebro: Cerebro | None = None):
        self.cerebro = cerebro or Cerebro()
        self.sesion: Sesion | None = None
        self.estado = 'reposo'
        self._lock = threading.RLock()
        self._turno_lock = threading.Lock()
        self._cancelado = threading.Event()
        self._hablando_hasta = 0.0
        self._fin_audio_t = 0.0
        self._t_primer_audio: float | None = None   # cuándo quedó lista la primera frase hablada
        self._ms_tts1: int | None = None
        tok.al_expropiar(self._expropiado)
        threading.Thread(target=self._vigilar_inactividad, name='inactividad', daemon=True).start()

    # ----------------------------------------------------------------- estado
    def _fase(self, estado: str, **extra):
        self.estado = estado
        emitir('estado', estado=estado, sesion=self.sesion.id if self.sesion else None, **extra)

    def info(self) -> dict:
        s = self.sesion
        return {'estado': self.estado, 'sesion': s.id if s else None, 'voz': bool(s and s.voz),
                'accesible': bool(s and s.accesible), 'turnos': len(s.recorrido) if s else 0}

    # ----------------------------------------------------------------- sesión
    def iniciar_sesion(self, voz: bool = True, accesible: bool = False, hablar: bool = True) -> dict:
        with self._lock:
            if self.sesion:
                self.cerrar_sesion(motivo='nueva')
            self.sesion = s = Sesion(voz, accesible, hablar)
            self._cancelado.clear()
            if voz:
                try:
                    s.token = tok.tomar('asistente')['token']
                except tok.Ocupado as exc:
                    s.voz = False
                    emitir('error', codigo='audio_ocupado', detalle=f'El audio lo usa: {exc.dueno_actual}')
            self._fase('reposo')
            saludo = P.SALUDO_ACCESIBLE if accesible else P.SALUDO
            audio = self._fragmentos(saludo, emitir_evento=False) if s.hablar else []
            return {'sesion': s.id, 'voz': s.voz, 'saludo': saludo, 'audio': audio}

    def cerrar_sesion(self, motivo: str = 'usuario') -> None:
        with self._lock:
            s = self.sesion
            if not s:
                return
            self.detener(silencioso=True)
            if s.token:
                tok.soltar(s.token)
            s.recorrido.clear(); s.ctx = Contexto()
            self.sesion = None
            self._fase('reposo')
            emitir('sesion_cerrada', motivo=motivo)

    def borrar_recorrido(self, sid: str) -> None:
        s = self._sesion(sid)
        s.recorrido.clear(); s.ctx = Contexto()

    def _sesion(self, sid: str) -> Sesion:
        s = self.sesion
        if not s or s.id != sid:
            raise LookupError('sesión inexistente o cerrada')
        s.uso = time.monotonic()
        if s.token:
            tok.valido(s.token)          # renueva el arriendo
        return s

    def _expropiado(self, saliente, nuevo):
        if saliente == 'asistente':
            self.detener(silencioso=True)
            emitir('error', codigo='audio_expropiado', detalle=f'El audio pasó a: {nuevo}')

    def _vigilar_inactividad(self):
        while True:
            time.sleep(5)
            s = self.sesion
            if s and self.estado == 'reposo' and time.monotonic() - s.uso > CFG['inactividad_s']:
                log.info('Sesión cerrada por inactividad')
                self.cerrar_sesion(motivo='inactividad')

    # ----------------------------------------------------------------- turnos
    def turno_voz(self, sid: str) -> None:
        s = self._sesion(sid)
        if not s.voz or not s.token:
            raise PermissionError('la sesión no tiene permiso de micrófono')
        # Espera breve: el turno anterior puede estar terminando de encolar su audio.
        if self.estado in _OCUPADO or not self._turno_lock.acquire(timeout=1.0):
            raise RuntimeError('ya hay un turno en curso')
        self._cancelado.clear()
        threading.Thread(target=self._turno_voz, args=(s,), name='turno-voz', daemon=True).start()

    def _turno_voz(self, s: Sesion):
        try:
            if not tok.valido(s.token):
                s.token = tok.tomar('asistente')['token']
            # Si Quibar acaba de hablar, se espera un instante: el micrófono no debe captar el final de su voz.
            if self.estado == 'hablando':
                self._fin_audio_t = time.monotonic()
            espera = PAUSA_TRAS_AUDIO_S - (time.monotonic() - self._fin_audio_t)
            if espera > 0:
                time.sleep(espera)
            self._fase('escuchando')
            try:
                cap = captura.escuchar(s.token, CFG['captura_max_s'], CFG['captura_silencio_s'], CFG['captura_sin_habla_s'])
                t_fin_captura = time.monotonic()     # la captura cierra tras captura_silencio_s de silencio
            except captura.MicNoDisponible as exc:
                log.warning('Micrófono no disponible: %s', exc)
                emitir('error', codigo='mic_no_disponible'); self._fase('reposo'); return
            if self._cancelado.is_set():
                return
            if not cap.hubo_habla or cap.duracion_s < 0.3:
                self._no_entendi(s, 'sin_habla'); return
            self._fase('transcribiendo')
            try:
                tr = stt.transcribir(cap.pcm, CFG['idioma'], sesgo=list(self.cerebro.fichas.especies and
                                     [e['nombre_comun'] for e in self.cerebro.fichas.especies.values()]))
            except stt.SttNoDisponible as exc:
                log.warning('Reconocimiento de voz no disponible: %s', exc)
                emitir('error', codigo='stt_no_disponible'); self._fase('reposo'); return
            finally:
                del cap                       # el audio no se guarda
            if self._cancelado.is_set():
                return
            texto = tr['texto'].strip()
            if len(texto) < 2 or es_ruido(texto):     # "s", "mmm", "gracias por ver el video": no es una pregunta
                log.info('Transcripción descartada como ruido: %r', texto[:60])
                self._no_entendi(s, 'transcripcion_vacia'); return
            if es_eco(texto, s.ultimo_dicho):           # el micrófono captó a Quibar: no conversa consigo mismo
                log.info('Transcripción descartada como eco de Quibar: %r', texto[:60])
                self._no_entendi(s, 'eco'); return
            turno_id = uuid.uuid4().hex[:12]
            emitir('transcrito', texto=texto, ms=tr.get('ms'), motor=tr.get('motor'), turno_id=turno_id)
            self._resolver_y_hablar(s, texto, origen='voz', ms_stt=tr.get('ms'), turno_id=turno_id,
                                    t_fin_captura=t_fin_captura)
        except tok.Ocupado as exc:
            log.warning('Audio ocupado por %s', exc.dueno_actual)
            emitir('error', codigo='audio_ocupado'); self._fase('reposo')
        except Exception:  # noqa: BLE001
            log.exception('turno de voz')                # el detalle queda en runtime/voice.log
            emitir('error', codigo='interno'); self._fase('reposo')
        finally:
            self._turno_lock.release()

    def turno_texto(self, sid: str, texto: str, cid: str = '') -> dict:
        s = self._sesion(sid)
        texto = ' '.join((texto or '').split())[:300]
        if not texto:
            raise ValueError('texto vacío')
        cid = (cid or '')[:64]
        if cid and cid in s.cids:                      # reenvío del mismo mensaje: no se procesa de nuevo
            log.info('Envío repetido ignorado (%s)', cid)
            return dict(s.cids[cid], repetido=True)
        ahora = time.monotonic()
        if not cid and s.ultimo_texto[0] == texto and ahora - s.ultimo_texto[1] < 2.0:
            log.info('Doble envío del mismo texto ignorado: %r', texto[:60])
            return {'repetido': True}
        s.ultimo_texto = (texto, ahora)
        if cid:
            s.cids[cid] = {'en_curso': True}
            if len(s.cids) > 50:
                s.cids.pop(next(iter(s.cids)))
        if not self._turno_lock.acquire(timeout=0.5):
            self.detener(silencioso=True)
            if not self._turno_lock.acquire(timeout=3):
                raise RuntimeError('ya hay un turno en curso')
        self._cancelado.clear()
        try:
            d = self._resolver_y_hablar(s, texto, origen='texto', turno_id=cid or uuid.uuid4().hex[:12])
            if cid:
                s.cids[cid] = d
            return d
        finally:
            self._turno_lock.release()

    def _no_entendi(self, s: Sesion, motivo: str):
        s.reintentos += 1
        if s.reintentos > 1:                 # segundo silencio seguido: no insistir
            s.reintentos = 0
            emitir('resolucion', respuesta=Respuesta(P.SIN_RESPUESTA_REPOSO, 'dialogo', 'reposo').dict(), repetir=False, reposo=True)
            self._hablar(P.SIN_RESPUESTA_REPOSO)
            return
        emitir('resolucion', respuesta=Respuesta(P.REPETIR, 'dialogo', 'repetir', motivo=motivo).dict(), repetir=True)
        self._hablar(P.REPETIR)

    def _resolver_y_hablar(self, s: Sesion, texto: str, origen: str, ms_stt=None, turno_id: str = '',
                           t_fin_captura: float | None = None) -> dict:
        self._fase('interpretando')
        t0 = time.monotonic()
        r = self.cerebro.responder(texto, s.ctx, cancelado=self._cancelado.is_set,
                                   fase=lambda estado: self._cancelado.is_set() or self._fase(estado))
        if self._cancelado.is_set():
            return {}
        s.reintentos = 0
        d = r.dict()
        d['pregunta'] = texto
        d['imagen_url'] = f'/media/{r.imagen}' if r.imagen else ''
        d['nombres'] = [self.cerebro.fichas.nombre(i) for i in r.especies]
        d['cientificos'] = [(self.cerebro.fichas.especies.get(i) or {}).get('nombre_cientifico', '') for i in r.especies]
        # Comparaciones: una foto por ave (solo cuando corresponde mostrar fichas).
        d['imagenes'] = ([f'/media/{img}' if (img := self.cerebro.fichas.imagen(i)) else '' for i in r.especies]
                         if r.ficha and len(r.especies) > 1 else [])
        d['ms_total'] = int((time.monotonic() - t0) * 1000) + (ms_stt or 0)
        d['turno'] = len(s.recorrido) + 1
        d['turno_id'] = turno_id or uuid.uuid4().hex[:12]
        s.recorrido.append({'n': d['turno'], 'pregunta': texto, 'respuesta': r.texto, 'tipo': r.tipo, 'ruta': r.ruta,
                            'origen': r.origen, 'especies': d['nombres'], 'via': origen})
        emitir('resolucion', respuesta=d)
        self._t_primer_audio, self._ms_tts1 = None, None
        if s.hablar or origen == 'voz':
            d['audio'] = self._hablar(r.texto)
        else:
            d['audio'] = []
            self._fase('reposo')
        # Latencia como la define el preinforme: desde que el visitante deja de hablar hasta el primer audio de Quibar.
        # = silencio de cierre de la captura + (Whisper + respuesta + síntesis de la primera frase).
        ms_primer_audio = None
        if origen == 'voz' and t_fin_captura is not None and self._t_primer_audio is not None:
            ms_primer_audio = int(CFG['captura_silencio_s'] * 1000 + (self._t_primer_audio - t_fin_captura) * 1000)
        registro.anotar_turno(origen, r.tipo, r.ruta, r.especies, r.campo,
                              ms_total=d['ms_total'], ms_stt=ms_stt, motivo=r.motivo,
                              ms_tts=self._ms_tts1, ms_primer_audio=ms_primer_audio)
        return d

    # ----------------------------------------------------------------- voz de salida
    def _fragmentos(self, texto: str, emitir_evento=True) -> list[dict]:
        frags = []
        for i, frase in enumerate(f for f in _ORACIONES.split(texto) if f.strip()):
            if self._cancelado.is_set():
                break
            t0 = time.monotonic()
            ident = tts.hablar(self.sesion.token if self.sesion else '', frase)
            if i == 0 and ident:                     # la primera frase ya tiene audio: para medir la latencia
                self._t_primer_audio = time.monotonic()
                self._ms_tts1 = int((self._t_primer_audio - t0) * 1000)
            f = {'i': i, 'texto': frase, 'audio_url': f'/api/tts/{ident}' if ident else ''}
            frags.append(f)
            if emitir_evento:
                emitir('fragmento', **f)
        return frags

    def _hablar(self, texto: str) -> list[dict]:
        if self.sesion is not None:
            self.sesion.ultimo_dicho = texto
        self._fase('hablando')
        frags = self._fragmentos(texto)
        # La interfaz avisa con fin_audio(); si no, se vuelve a reposo por tiempo (≈ 70 ms por letra).
        self._hablando_hasta = time.monotonic() + 2 + 0.07 * len(texto)
        threading.Thread(target=self._volver_a_reposo, daemon=True).start()
        return frags

    def _volver_a_reposo(self):
        while time.monotonic() < self._hablando_hasta:
            time.sleep(0.25)
            if self.estado != 'hablando':
                return
        if self.estado == 'hablando':
            self._fin_audio_t = time.monotonic()
            self._fase('reposo')

    def fin_audio(self, sid: str) -> None:
        self._sesion(sid)
        if self.estado == 'hablando':
            self._fin_audio_t = time.monotonic()
            self._fase('reposo')

    def repetir(self, sid: str) -> dict:
        s = self._sesion(sid)
        r = s.ctx.ultima
        if not r:
            raise LookupError('no hay respuesta para repetir')
        self._cancelado.clear()
        emitir('resolucion', respuesta=dict(r.dict(), repetida=True))
        return {'texto': r.texto, 'audio': self._hablar(r.texto)}

    def detener(self, silencioso: bool = False) -> None:
        self._cancelado.set()
        captura.cancelar()
        tts.detener()
        if not silencioso:
            emitir('cancelado')
        self._fase('reposo')

    # ----------------------------------------------------------------- evaluación
    def reportar(self, sid: str, turno: int) -> None:
        s = self._sesion(sid)
        fila = next((t for t in s.recorrido if t['n'] == turno), None)
        if not fila:
            raise LookupError('turno inexistente')
        fila['reportado'] = True
        reg = {'cuando': time.strftime('%Y-%m-%d %H:%M'), 'tipo': fila['tipo'], 'ruta': fila['ruta'], 'especies': fila['especies']}
        if CFG['registro_evaluacion']:
            reg.update(pregunta=fila['pregunta'], respuesta=fila['respuesta'])
        RUNTIME.mkdir(parents=True, exist_ok=True)
        with open(RUNTIME / 'reportes.jsonl', 'a', encoding='utf-8') as f:
            f.write(json.dumps(reg, ensure_ascii=False) + '\n')
