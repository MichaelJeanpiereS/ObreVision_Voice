"""Estabilidad del modelo de lenguaje con modelos SIMULADOS (no es Qwen real): tiempos máximos,
caída de llama-server, error 0xc000001d, tope del prompt y carga en segundo plano."""
import _aislar  # noqa: F401  (runtime/ temporal: las pruebas no tocan el registro real)
import builtins, sys, threading, time, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from generacion import llm, prompts as PR  # noqa: E402
from respuestas import Cerebro, Contexto  # noqa: E402


def setUpModule():
    # Estas pruebas revisan la redacción con Qwen; usan preguntas simples ("¿qué come…?") como ejemplo,
    # así que desactivan el atajo por plantilla. PruebaPreguntasSimples lo prueba activado.
    from config import CFG
    CFG['plantilla_preguntas_simples'] = False


def tearDownModule():
    from config import CFG
    CFG['plantilla_preguntas_simples'] = True


MSG = [{'role': 'system', 'content': 's'}, {'role': 'user', 'content': 'u'}]


class Lento:
    """Entrega un trozo cada 0,2 s, sin terminar nunca."""
    def create_chat_completion(self, **kw):
        while True:
            time.sleep(0.2)
            yield {'choices': [{'delta': {'content': 'bla '}}]}


class Caido:
    vivo = False
    detenido = False
    def create_chat_completion(self, **kw):
        raise ConnectionResetError('conexión cerrada')
    def detener(self):
        Caido.detenido = True


class Estabilidad(unittest.TestCase):
    def tearDown(self):
        llm._modelo = None
        llm._reinicios = 0

    def test_tiempo_maximo_de_generacion(self):
        llm._modelo = Lento()
        with mock.patch.object(llm, 'tiempo_max', return_value=0.5):
            t0 = time.monotonic()
            self.assertEqual(llm.chat(MSG), '')               # '' = usar el respaldo
            self.assertLess(time.monotonic() - t0, 2.0)
        self.assertFalse(llm._lock.locked())

    def test_tiempo_agotado_usa_lo_redactado_hasta_la_ultima_oracion(self):
        class Hablador:
            def create_chat_completion(self, **kw):
                for t in ['La huala bucea ', 'para comer peces pequeños. ', 'También ', 'come ']:
                    yield {'choices': [{'delta': {'content': t}}]}
                while True:
                    time.sleep(0.2)
                    yield {'choices': [{'delta': {'content': 'bla '}}]}
        llm._modelo = Hablador()
        t0 = time.monotonic()
        self.assertEqual(llm.chat(MSG, limite_s=0.5), 'La huala bucea para comer peces pequeños.')
        self.assertLess(time.monotonic() - t0, 2.0)

    def test_presupuesto_del_turno_incluye_el_reintento(self):
        llamadas = []
        def lento(mensajes, tope, temperatura=0.4, cancelado=None, limite_s=None):
            llamadas.append(limite_s); time.sleep(limite_s); return 'Hola, soy Quibar.'   # siempre rechazada
        c = Cerebro()
        with mock.patch.object(llm, 'disponible', return_value=True), mock.patch.object(llm, 'chat', lento), \
             mock.patch.object(llm, 'tiempo_max', return_value=1.0):
            t0 = time.monotonic()
            r = c.responder('¿Qué come la tagua común?', Contexto())
            dur = time.monotonic() - t0
        self.assertEqual(len(llamadas), 1)                    # no queda tiempo para el reintento
        self.assertLess(dur, 1.8)
        self.assertNotEqual(r.ruta, 'generado')               # respondió con las fichas

    def test_servidor_caido_se_libera_y_se_reintenta(self):
        llm._modelo = Caido()
        with mock.patch.object(llm, 'precargar_en_fondo') as recargar:
            self.assertEqual(llm.chat(MSG), '')
            recargar.assert_called_once()
        self.assertIsNone(llm._modelo); self.assertTrue(Caido.detenido)
        llm._reinicios = llm.MAX_REINICIOS
        llm._modelo = Caido()
        with mock.patch.object(llm, 'precargar_en_fondo') as recargar:
            llm.chat(MSG)
            recargar.assert_not_called()                      # no reintenta para siempre
        self.assertEqual(llm.estado()['estado'], 'error')

    def test_modelo_ocupado_no_encola(self):
        class Ocupado:
            def acquire(self, timeout=None): return False
            def release(self): raise AssertionError('no debía liberar un candado que no tomó')
        llm._modelo = Lento()
        with mock.patch.object(llm, '_lock', Ocupado()):
            self.assertEqual(llm.chat(MSG), '')

    def test_error_0xc000001d_se_explica(self):
        exc = OSError('[WinError -1073741795] Windows Error 0xc000001d')
        self.assertIn('descargar_motor.py', llm.explicar_error(exc))
        self.assertIn('AVX', llm.explicar_error(exc))

    def test_import_que_revienta_no_deja_cargando(self):
        real = builtins.__import__
        def falso(nombre, *a, **k):
            if nombre == 'llama_cpp':
                raise OSError('[WinError -1073741795] Windows Error 0xc000001d')
            return real(nombre, *a, **k)
        with mock.patch.object(llm, 'ruta_modelo', return_value=Path(__file__)), \
             mock.patch('generacion.servidor_llama.binario', return_value=None), \
             mock.patch('builtins.__import__', side_effect=falso):
            self.assertFalse(llm._cargar_seguro())
        self.assertEqual(llm.estado()['estado'], 'error'); self.assertIn('0xc000001d', llm.estado()['detalle'])

    def test_sin_modelo_responde_igual(self):
        r = Cerebro().responder('¿Qué come la tagua común?', Contexto())
        self.assertIn(r.ruta, ('plantilla', 'extracto')); self.assertTrue(r.texto)

    def test_prompt_acotado(self):
        largo = '\n'.join(f'- Dato {i}: ' + 'palabra ' * 30 for i in range(80))
        m = PR.mensajes('tarea', 'pregunta ' * 200, largo, 'contexto')
        total = sum(len(x['content']) for x in m)
        self.assertLess(total / 3.0 + max(PR.MAX_TOKENS.values()), 2048)  # estimación conservadora de tokens
        self.assertTrue(PR.recortar_fuentes(largo).endswith(('.', ' ')) or '\n' in PR.recortar_fuentes(largo))

    def test_carga_en_segundo_plano_no_bloquea(self):
        evento = threading.Event()
        with mock.patch.object(llm, 'cargar', side_effect=lambda: evento.wait(2)):
            t0 = time.monotonic()
            llm.precargar_en_fondo()
            self.assertLess(time.monotonic() - t0, 0.2)
            evento.set()


if __name__ == '__main__':
    unittest.main(verbosity=2)
