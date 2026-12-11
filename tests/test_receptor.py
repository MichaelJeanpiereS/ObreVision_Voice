import _aislar  # noqa: F401  (runtime/ temporal: las pruebas no tocan el registro real)
import hashlib, sys, tempfile, types, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class Cursor:
    def __init__(self, db): self.db, self.res, self.sql = db, [], []
    def execute(self, sql, params=()):
        self.sql.append((' '.join(sql.split()), params)); s = sql.lower()
        if 'from dispositivos' in s:
            self.res = [{'id_dispositivo': 7, 'activo': 1}] if self.db['uuid_ok'] else []
        elif 'from asistente_documentos_destinos x join' in s:
            self.res = [d for d in self.db['docs'] if d['pendiente']]
        elif 'from asistente_documentos where contenido is not null' in s:
            self.res = [d for d in self.db['docs'] if d['contenido'] is not None or d['operacion'] == 'eliminar']
        elif s.startswith('update asistente_documentos_destinos'):
            self.db['confirmados'].append(params)
        elif s.startswith('update asistente_documentos d set d.contenido = null'):
            self.db['vaciados'].append(params)
    def fetchall(self): return self.res
    def fetchone(self): return self.res[0] if self.res else None


class Conexion:
    def __init__(self, db): self.db = db
    def cursor(self, dictionary=False): return Cursor(self.db)
    def commit(self): self.db['commits'] += 1
    def __enter__(self): return self
    def __exit__(self, *a): return False


def doc(i, esp, texto, op='publicar', sha=None, version=1):
    return {'id_documento': i, 'id_especie': esp, 'titulo': f'Doc {i}', 'fuente': 'prueba', 'version': version,
            'operacion': op, 'sha256': sha if sha is not None else hashlib.sha256(texto.encode()).hexdigest() if texto else None,
            'contenido': texto, 'pendiente': True}


class PruebaReceptor(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        from recuperacion import receptor, documentos
        self.r = receptor
        receptor.RAIZ = documentos.RAIZ = Path(self.tmp.name) / 'conocimiento'
        receptor.RUNTIME = Path(self.tmp.name) / 'runtime'
        receptor.credenciales_mysql = lambda: {'host': 'x'}
        self.db = {'docs': [], 'confirmados': [], 'vaciados': [], 'commits': 0, 'uuid_ok': True}
        mod = types.ModuleType('mysql.connector'); mod.connect = lambda **kw: Conexion(self.db)
        pkg = types.ModuleType('mysql'); pkg.connector = mod; sys.modules['mysql'] = pkg; sys.modules['mysql.connector'] = mod

    def tearDown(self): self.tmp.cleanup()

    def test_equipo_guarda_confirma_y_vacia(self):
        self.r.uuid_panel = lambda: '11111111-1111-1111-1111-111111111111'
        self.db['docs'] = [doc(1, 6, 'Texto largo del pato anteojillo.'), doc(2, None, 'El embalse Angostura.'),
                           doc(3, 6, 'alterado', sha='0' * 64)]
        rec = self.r.Receptor()
        self.assertEqual(rec.ciclo(), 2)
        self.assertIn('Texto largo', (self.r.RAIZ / 'especies/6/doc_1.md').read_text())
        self.assertTrue((self.r.RAIZ / 'general/doc_2.md').is_file())
        self.assertFalse((self.r.RAIZ / 'especies/6/doc_3.md').exists())
        estados = {p[3]: p[0] for p in self.db['confirmados']}
        self.assertEqual(estados, {1: 'aplicado', 2: 'aplicado', 3: 'error'})
        self.assertEqual(sorted(p[0] for p in self.db['vaciados']), [1, 2])   # el con error no se vacía

    def test_eliminar_borra_el_archivo(self):
        self.r.uuid_panel = lambda: '11111111-1111-1111-1111-111111111111'
        destino = self.r.RAIZ / 'especies/6/doc_1.md'; destino.parent.mkdir(parents=True); destino.write_text('viejo')
        self.db['docs'] = [doc(1, 6, None, op='eliminar', version=2)]
        self.assertEqual(self.r.Receptor().ciclo(), 1)
        self.assertFalse(destino.exists())

    def test_suelto_lee_sin_confirmar_ni_registrarse(self):
        self.r.uuid_panel = lambda: None
        self.db['docs'] = [doc(1, 6, 'Texto del pato anteojillo.')]
        rec = self.r.Receptor()
        self.assertEqual(rec.ciclo(), 1)
        self.assertEqual(rec.ciclo(), 0)          # la misma versión no se vuelve a aplicar
        self.assertEqual(self.db['confirmados'], [])
        self.assertEqual(self.db['vaciados'], [])
        self.assertIn('solo lectura', rec.estado['modo'])


class PruebaConocimiento(unittest.TestCase):
    def test_documento_largo_responde_lo_que_la_ficha_no_tiene(self):
        import os
        from respuestas import Cerebro, Contexto
        from recuperacion import documentos
        with tempfile.TemporaryDirectory() as tmp:
            documentos.RAIZ = Path(tmp)
            (Path(tmp) / 'especies/6').mkdir(parents=True)
            (Path(tmp) / 'especies/6/doc_9.md').write_text(
                '---\ntitulo: Reproducción del pato anteojillo (texto de prueba)\n---\n'
                'La hembra pone entre cinco y siete huevos en nidos ocultos entre la vegetación de la ribera. '
                'El macho vigila el territorio durante la incubación.', encoding='utf-8')
            (Path(tmp) / 'especies/16').mkdir(parents=True)
            (Path(tmp) / 'especies/16/doc_10.md').write_text(
                '---\ntitulo: Gaviota de Franklin (texto de prueba)\n---\nEs una gaviota migratoria que llega desde Norteamérica.', encoding='utf-8')
            c = Cerebro()
            r = c.responder('¿Cuántos huevos pone el pato anteojillo?', Contexto())
            self.assertEqual(r.especies, [6]); self.assertIn('huevos', r.texto); self.assertEqual(r.ruta, 'extracto')
            self.assertIn('Reproducción', r.origen)
            # Ficha vacía + documento: responde desde el documento en vez de abstenerse.
            r = c.responder('Háblame de la gaviota de Franklin', Contexto())
            self.assertEqual(r.especies, [16]); self.assertIn('migratoria', r.texto)


if __name__ == '__main__':
    unittest.main(verbosity=2)
