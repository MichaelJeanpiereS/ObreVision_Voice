"""llama-server: arranque, espera de /health, lectura del streaming y cierre del proceso."""
import _aislar  # noqa: F401  (runtime/ temporal: las pruebas no tocan el registro real)
import os, stat, sys, tempfile, textwrap, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from generacion import servidor_llama  # noqa: E402

# Un "llama-server" falso que habla el mismo protocolo que el real.
FALSO = textwrap.dedent('''\
    #!/usr/bin/env python3
    import json, sys, time
    from http.server import BaseHTTPRequestHandler, HTTPServer
    a = sys.argv; puerto = int(a[a.index('--port') + 1])
    if '--romper' in open(a[a.index('-m') + 1]).read():
        print('error: illegal instruction'); sys.exit(3)
    time.sleep(0.5)                                   # "cargando el modelo"
    class H(BaseHTTPRequestHandler):
        def log_message(self, *x): pass
        def do_GET(self):
            self.send_response(200 if self.path == '/health' else 404); self.end_headers(); self.wfile.write(b'{"status":"ok"}')
        def do_POST(self):
            pedido = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            self.send_response(200); self.send_header('Content-Type', 'text/event-stream'); self.end_headers()
            for t in ['La tagua ', 'come ', 'plantas.']:
                self.wfile.write(('data: ' + json.dumps({'choices': [{'delta': {'content': t}}]}) + '\\n\\n').encode())
            self.wfile.write(('data: ' + json.dumps({'choices': [{'delta': {}}], 'max': pedido['max_tokens']}) + '\\n\\n').encode())
            self.wfile.write(b'data: [DONE]\\n\\n')
    HTTPServer(('127.0.0.1', puerto), H).serve_forever()
''')


class PruebaServidor(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.exe = d / ('llama-server.py' if os.name == 'nt' else 'llama-server')   # Windows no ejecuta scripts directo
        self.exe.write_text(FALSO); self.exe.chmod(self.exe.stat().st_mode | stat.S_IEXEC)
        self.modelo = d / 'modelo.gguf'; self.modelo.write_text('ok')
        servidor_llama.RUNTIME = d / 'runtime'

    def tearDown(self):
        self.tmp.cleanup()

    def test_arranca_responde_en_streaming_y_se_cierra(self):
        s = servidor_llama.ServidorLlama(self.exe)
        s.iniciar(str(self.modelo), hilos=2, capas_gpu=-1, espera_s=15)
        try:
            partes = list(s.create_chat_completion([{'role': 'user', 'content': 'hola'}], max_tokens=50))
            texto = ''.join(p['choices'][0]['delta']['content'] for p in partes)
            self.assertEqual(texto, 'La tagua come plantas.')
            self.assertIsNone(s.proc.poll())                   # sigue vivo entre preguntas
        finally:
            proc = s.proc; s.detener()
        self.assertIsNotNone(proc.poll())                      # cerrado al terminar

    def test_si_el_motor_muere_al_arrancar_explica_por_que(self):
        self.modelo.write_text('--romper')
        s = servidor_llama.ServidorLlama(self.exe)
        with self.assertRaises(RuntimeError) as ctx:
            s.iniciar(str(self.modelo), hilos=2, capas_gpu=0, espera_s=15)
        self.assertIn('illegal instruction', str(ctx.exception))

    def test_sin_gpu_no_pide_capas(self):
        s = servidor_llama.ServidorLlama(self.exe)
        self.assertFalse(s.usa_gpu)                            # no hay ggml-cuda junto al ejecutable


class PruebaLLMConServidor(unittest.TestCase):
    def test_llm_usa_el_servidor_y_la_respuesta_llega_al_asistente(self):
        from generacion import llm
        tmp = tempfile.TemporaryDirectory(); d = Path(tmp.name)
        exe = d / ('llama-server.py' if os.name == 'nt' else 'llama-server'); exe.write_text(FALSO); exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
        (d / 'm.gguf').write_text('ok')
        servidor_llama.RUNTIME = d
        viejo = (llm._modelo, llm.ruta_modelo, servidor_llama.binario)
        llm._modelo = None
        llm.ruta_modelo = lambda: d / 'm.gguf'
        servidor_llama.binario = lambda: exe
        try:
            self.assertTrue(llm.cargar())
            self.assertEqual(llm.estado()['motor'], 'llama-server')
            self.assertEqual(llm.generar('¿qué come la tagua?', '- Alimentación: plantas'), 'La tagua come plantas.')
        finally:
            llm.detener(); llm._modelo, llm.ruta_modelo, servidor_llama.binario = viejo; tmp.cleanup()


if __name__ == '__main__':
    unittest.main(verbosity=2)
