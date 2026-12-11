import _aislar  # noqa: F401  (runtime/ temporal: las pruebas no tocan el registro real)
import json, sys, threading, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import api, orquestador, registro  # noqa: E402
from audio import captura  # noqa: E402
from stt import motor as stt  # noqa: E402
from tts import motor as tts  # noqa: E402


class Eventos:
    def __init__(self):
        self.lista = []
        orquestador.conectar_emisor(lambda e, d: self.lista.append((e, d)))
    def tipos(self): return [e for e, _ in self.lista]
    def esperar(self, cond, t=3):
        fin = time.time() + t
        while time.time() < fin:
            if cond(): return True
            time.sleep(0.02)
        return False


class PruebaAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.originales = (captura.escuchar, stt.transcribir, tts.sintetizar)
        cls.orq = orquestador.Orquestador()
        api.configurar(cls.orq)
        cls.c = api.app.test_client()
        tts.sintetizar = lambda texto, idioma='es', velocidad=1.0: b'RIFF' + texto.encode()   # sin Piper

    @classmethod
    def tearDownClass(cls):
        cls.orq.cerrar_sesion()
        captura.escuchar, stt.transcribir, tts.sintetizar = cls.originales

    def setUp(self):
        self.ev = Eventos()
        self.frase = 'Cuéntame sobre el pato anteojillo'
        captura.escuchar = lambda token, *a: captura.Captura(b'\0\0' * 16000, True, 1.0)
        stt.transcribir = lambda pcm, idioma=None, sesgo=None: {'texto': self.frase, 'ms': 300, 'motor': 'falso'}

    def sesion(self, **kw):
        r = self.c.post('/api/asistente/sesion', json={'voz': True, **kw}).get_json()
        self.assertTrue(r['ok']); return r

    def test_estado(self):
        d = self.c.get('/api/asistente/estado').get_json()
        self.assertEqual(d['datos']['especies'], 17); self.assertEqual(d['datos']['con_ficha'], 15)
        self.assertTrue(d['especies'][0]['imagen_url'].startswith('/media/'))

    def test_turno_de_voz_completo(self):
        s = self.sesion()
        self.assertIn('Quibar', s['saludo']); self.assertTrue(s['audio'][0]['audio_url'])
        self.assertEqual(self.c.post('/api/asistente/turno', json={'sesion': s['sesion']}).status_code, 202)
        self.assertTrue(self.ev.esperar(lambda: 'fragmento' in self.ev.tipos()))
        estados = [d['estado'] for e, d in self.ev.lista if e == 'estado'][1:]
        self.assertEqual(estados[:4], ['escuchando', 'transcribiendo', 'interpretando', 'hablando'])
        res = next(d for e, d in self.ev.lista if e == 'resolucion')['respuesta']
        self.assertEqual(res['nombres'], ['Pato anteojillo']); self.assertTrue(res['imagen_url'])
        frag = next(d for e, d in self.ev.lista if e == 'fragmento')
        self.assertEqual(self.c.get(frag['audio_url']).data[:4], b'RIFF')
        self.assertEqual(self.c.get(frag['audio_url']).status_code, 404)        # se entrega una sola vez
        self.c.post('/api/asistente/fin_audio', json={'sesion': s['sesion']})
        self.assertEqual(self.orq.estado, 'reposo')
        # El registro mide el turno por voz hasta el primer audio, con el silencio de cierre incluido
        self.assertTrue(self.ev.esperar(lambda: any(f.get('via') == 'voz' for f in registro.leer())))
        fila = [f for f in registro.leer() if f.get('via') == 'voz'][-1]
        self.assertEqual(fila['ms_stt'], 300)
        self.assertIsNotNone(fila['ms_tts'])
        self.assertGreaterEqual(fila['ms_primer_audio'], 1100)
        # Seguimiento por contexto y recorrido
        self.frase = '¿Y qué come?'
        self.c.post('/api/asistente/turno', json={'sesion': s['sesion']})
        self.assertTrue(self.ev.esperar(lambda: sum(e == 'resolucion' for e, _ in self.ev.lista) == 2))
        rec = self.c.get(f"/api/asistente/recorrido?sesion={s['sesion']}").get_json()['recorrido']
        self.assertEqual([t['especies'] for t in rec], [['Pato anteojillo'], ['Pato anteojillo']])

    def test_texto_repetir_reporte_y_cierre(self):
        s = self.sesion(voz=False)
        r = self.c.post('/api/asistente/texto', json={'sesion': s['sesion'], 'texto': '¿Qué come la tagua común?'}).get_json()
        self.assertEqual(r['respuesta']['ruta'], 'plantilla')
        rep = self.c.post('/api/asistente/repetir', json={'sesion': s['sesion']}).get_json()
        self.assertEqual(rep['texto'], r['respuesta']['texto'])
        self.assertTrue(self.c.post('/api/asistente/reporte', json={'sesion': s['sesion'], 'turno': 1}).get_json()['ok'])
        self.c.post('/api/asistente/cerrar', json={})
        self.assertEqual(self.c.post('/api/asistente/texto', json={'sesion': s['sesion'], 'texto': 'hola'}).status_code, 404)
        self.assertIn('sesion_cerrada', self.ev.tipos())

    def test_silencio_pide_repetir_una_vez(self):
        captura.escuchar = lambda token, *a: captura.Captura(b'', False, 4.5)
        s = self.sesion()
        for _ in range(2):
            self.c.post('/api/asistente/turno', json={'sesion': s['sesion']})
            self.ev.esperar(lambda: self.orq.estado == 'hablando' and not self.orq._turno_lock.locked())
            self.c.post('/api/asistente/fin_audio', json={'sesion': s['sesion']})
        res = [d for e, d in self.ev.lista if e == 'resolucion']
        self.assertTrue(res[0].get('repetir')); self.assertTrue(res[1].get('reposo'))

    def test_detener_cancela_la_escucha(self):
        ev = threading.Event()
        def lento(token, *a):
            ev.wait(2); return captura.Captura(b'\0\0' * 16000, True, 1.0)
        captura.escuchar = lento
        s = self.sesion()
        self.c.post('/api/asistente/turno', json={'sesion': s['sesion']})
        self.assertEqual(self.c.post('/api/asistente/turno', json={'sesion': s['sesion']}).status_code, 409)
        self.c.post('/api/asistente/detener'); ev.set()
        time.sleep(0.2)
        self.assertIn('cancelado', self.ev.tipos())
        self.assertNotIn('transcrito', self.ev.tipos())

    def test_inactividad_borra_la_sesion(self):
        s = self.sesion(voz=False, hablar=False)
        self.c.post('/api/asistente/texto', json={'sesion': s['sesion'], 'texto': 'qué come el cisne'})
        self.orq.sesion.uso -= 10_000
        self.assertTrue(self.ev.esperar(lambda: ('sesion_cerrada', {'motivo': 'inactividad'}) in self.ev.lista, t=7))
        self.assertIsNone(self.orq.sesion)

    def test_mismo_envio_no_se_duplica(self):
        s = self.sesion(voz=False, hablar=False)
        datos = {'sesion': s['sesion'], 'texto': '¿Qué come la tagua común?', 'cid': 'c-prueba-1'}
        r1 = self.c.post('/api/asistente/texto', json=datos).get_json()['respuesta']
        r2 = self.c.post('/api/asistente/texto', json=datos).get_json()['respuesta']
        self.assertTrue(r2.get('repetido')); self.assertEqual(r1['turno_id'], r2['turno_id'])
        self.assertEqual([e for e, _ in self.ev.lista].count('resolucion'), 1)
        self.assertEqual(len(self.orq.sesion.recorrido), 1)
        # sin id: el mismo texto dos veces seguidas (Enter + clic) se atiende una vez
        sin = {'sesion': s['sesion'], 'texto': 'háblame de la huala'}
        self.c.post('/api/asistente/texto', json=sin); self.c.post('/api/asistente/texto', json=sin)
        self.assertEqual(len(self.orq.sesion.recorrido), 2)

    def test_ruido_de_voz_no_se_muestra_como_pregunta(self):
        s = self.sesion()
        self.frase = 's'
        self.c.post('/api/asistente/turno', json={'sesion': s['sesion']})
        self.assertTrue(self.ev.esperar(lambda: 'resolucion' in self.ev.tipos()))
        self.assertNotIn('transcrito', self.ev.tipos())
        res = next(d for e, d in self.ev.lista if e == 'resolucion')
        self.assertTrue(res.get('repetir')); self.assertEqual(res['respuesta']['especies'], [])

    def test_eco_de_quibar_no_se_responde(self):
        s = self.sesion()
        self.orq.sesion.ultimo_dicho = ('El pato anteojillo es residente en Chile y suele verse en ríos de aguas rápidas '
                                        'y lagos de la zona central y sur.')
        self.frase = 'el pato anteojillo es residente en Chile y suele verse en ríos de aguas rápidas'
        self.c.post('/api/asistente/turno', json={'sesion': s['sesion']})
        self.assertTrue(self.ev.esperar(lambda: 'resolucion' in self.ev.tipos()))
        self.assertNotIn('transcrito', self.ev.tipos())
        self.assertEqual(next(d for e, d in self.ev.lista if e == 'resolucion')['respuesta']['motivo'], 'eco')

    def test_no_abre_el_micro_dos_veces(self):
        s = self.sesion()
        lento = threading.Event()
        captura.escuchar = lambda token, *a: (lento.wait(2), captura.Captura(b'\0\0' * 16000, True, 1.0))[1]
        self.assertEqual(self.c.post('/api/asistente/turno', json={'sesion': s['sesion']}).status_code, 202)
        self.assertTrue(self.ev.esperar(lambda: self.orq.estado == 'escuchando'))
        self.assertEqual(self.c.post('/api/asistente/turno', json={'sesion': s['sesion']}).status_code, 409)
        lento.set()
        self.assertTrue(self.ev.esperar(lambda: 'resolucion' in self.ev.tipos()))

    def test_errores_sin_detalle_tecnico(self):
        s = self.sesion()
        def falla(*a, **k): raise stt.SttNoDisponible('pywhispercpp: DLL load failed C:\\ruta\\interna')
        stt.transcribir = falla
        self.c.post('/api/asistente/turno', json={'sesion': s['sesion']})
        self.assertTrue(self.ev.esperar(lambda: 'error' in self.ev.tipos()))
        err = next(d for e, d in self.ev.lista if e == 'error')
        self.assertEqual(err['codigo'], 'stt_no_disponible'); self.assertNotIn('detalle', err)

    def test_comparacion_trae_una_foto_por_ave(self):
        s = self.sesion(voz=False, hablar=False)
        r = self.c.post('/api/asistente/texto', json={'sesion': s['sesion'],
                        'texto': '¿Cuál es la diferencia entre el pato rana y el pato cuchara?'}).get_json()['respuesta']
        self.assertTrue(r['ficha']); self.assertEqual(len(r['imagenes']), 2); self.assertTrue(all(r['imagenes']))
        r = self.c.post('/api/asistente/texto', json={'sesion': s['sesion'], 'texto': 'gracias'}).get_json()['respuesta']
        self.assertFalse(r['ficha']); self.assertEqual(r['imagenes'], [])

    def test_media_no_sale_de_la_carpeta(self):
        self.assertEqual(self.c.get('/media/../config.py').status_code, 404)
        self.assertEqual(self.c.get('/media/catalogo_local.json').status_code, 404)

    def test_eventos_sse(self):
        r = self.c.get('/api/asistente/eventos', buffered=False)
        primero = next(r.response).decode() if isinstance(next(iter([0])), int) else ''
        self.assertIn('event: estado', primero); r.close()


if __name__ == '__main__':
    unittest.main(verbosity=2)
