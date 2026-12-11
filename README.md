# ObreVision Voice · Quibar

Quibar es el guía por voz del observatorio de aves de Angostura. El visitante le pregunta en voz alta (o escribe) por alguna de las 17 aves del catálogo y Quibar responde hablando, con datos tomados de las fichas del observatorio. Todo corre en el equipo, sin internet.

## Cómo funciona

```
micrófono ─► Whisper Base (voz a texto)
          ─► NLU: intención, especie y tema (nlu/)
          ─► búsqueda BM25 en las fichas y en datos/conocimiento (recuperacion/)
          ─► Qwen2.5 1.5B redacta la respuesta solo con esos extractos (generacion/)
          ─► validador: descarta textos que nombran otra ave o datos sin respaldo
          ─► Piper (texto a voz) ─► altavoz + interfaz web
```

Las preguntas simples (qué come, dónde vive, si es nocturna) salen directo de la ficha. Si Qwen pasa de 5 s, falla o su texto no pasa el validador, Quibar responde con una plantilla o un extracto de la ficha. Nunca queda sin respuesta.

| Componente | Modelo (pre-entrenado) | Tamaño |
| --- | --- | --- |
| Voz a texto | Whisper Base multilingüe (`ggml-base.bin`, whisper.cpp) | 148 MB |
| Redacción | Qwen2.5-1.5B-Instruct Q4_K_M (`.gguf`, llama.cpp) | 1,1 GB |
| Texto a voz | Piper `es_MX-ald-medium` | 63 MB |

Los modelos no están en el repositorio: `descargar_modelos.py` los baja desde Hugging Face a la carpeta `modelos/`.

## Requisitos

- Windows 10 u 11 (para la Jetson ver `LEEME.txt`)
- Python 3.11 o 3.12, instalado desde python.org con la opción "Add python.exe to PATH"
- Unos 2 GB libres de disco, micrófono y parlantes
- Internet solo durante la instalación

## Instalación

```bat
git clone https://github.com/MichaelJeanpiereS/ObreVision_Voice.git
cd ObreVision_Voice
INSTALAR_WINDOWS.bat
```

El instalador crea el entorno `.venv`, instala `requirements.txt`, baja el motor de llama.cpp (`descargar_motor.py`) y los tres modelos (`descargar_modelos.py`). Con GPU NVIDIA usa `INSTALAR_WINDOWS.bat cuda`.

Para comprobar que todo quedó bien:

```bat
.venv\Scripts\python.exe iniciar.py --diagnostico
```

## Ejecución

- `INICIAR_VOICE.bat` abre Quibar en su ventana.
- `INICIAR_VOICE_NAVEGADOR.bat` lo abre en el navegador y deja la consola visible.

La interfaz queda en http://127.0.0.1:8770. Al iniciar, el visitante acepta el aviso de privacidad y conversa con el botón del micrófono o escribiendo. Dentro de Quibar, `Ctrl+E` muestra el estado de los modelos.

## Evaluación del modelo

```bat
.venv\Scripts\python.exe evaluacion\evaluar.py --con-modelo
```

Corre las 50 consultas de `evaluacion/consultas.json` (preguntas abiertas, ambiguas, de seguimiento y fuera del catálogo) y guarda `evaluacion/resultados.json`. Los resultados también se ven en la interfaz, en http://127.0.0.1:8770/#evaluacion. Sin `--con-modelo` evalúa solo las plantillas y extractos, sin cargar Qwen.

Resultado con Qwen real en CPU (10-12-2026), frente a la corrida anterior y a las metas del preinforme:

| Métrica | 05-12-2026 | 10-12-2026 | Meta (preinforme) |
| --- | --- | --- | --- |
| Respuestas correctas | 46 de 50 (90 %) | 50 de 50 (100 %) | ≥ 95 % |
| Respuestas sobre otra especie | 0 | 0 | 0 |
| Abstención correcta / incorrecta | 100 % / 0 % | 100 % / 0 % | ≥ 90 % / ≤ 10 % |
| Latencia mediana | 3,2 s | 3,7 s | ≤ 5 s |
| Latencia p95 | 10,1 s | 6,0 s | ≤ 8 s |

Qué cambió entre ambas corridas:
- Las preguntas que piden una lista ("¿qué ave come peces?") y las subjetivas ("¿la más bonita?") se responden desde las fichas, sin Qwen.
- Qwen tiene un presupuesto de 5 s por turno (`llm_tiempo_max`), reintento incluido. Si se acaba, Quibar dice lo redactado hasta la última oración completa o responde con la ficha.
- Las preguntas simples con dato exacto en la ficha (qué come, dónde vive, conservación, si es de día o de noche) se responden con plantilla, sin Qwen (`plantilla_preguntas_simples`). Qwen redacta lo abierto: "cuéntame sobre", "por qué", comparaciones o cuando el visitante pide detalle.

La latencia se mide en modo texto: por voz se suman la detección de silencio (1,1 s) y Whisper.

## Registro y monitoreo

Cada respuesta agrega una línea a `runtime/turnos.jsonl` con fecha, vía (voz o texto), ruta de la respuesta, especie, latencia y versión de los modelos. No guarda el texto de la pregunta, la respuesta ni el audio. Se desactiva con `"registro_turnos": false` en `datos/config.json`.

```bat
.venv\Scripts\python.exe evaluacion\monitoreo.py --desde 2026-12-01
```

Resume ese registro y marca las métricas que superan su umbral:

- **Latencia por voz**, como la define el preinforme: desde que el visitante deja de hablar hasta el primer audio de Quibar (meta: mediana ≤ 5 s, p95 ≤ 8 s). Se desglosa por etapa: silencio de cierre, Whisper, respuesta y primera frase de Piper.
- Latencia por texto, rechazos del validador, abstenciones, "no te entendí" por voz y reportes de los visitantes.

Para medir la latencia por voz, haz unas 20 preguntas habladas en Quibar y corre el comando.

## Pruebas

```bat
.venv\Scripts\python.exe -m unittest discover -s tests
```

Las pruebas no necesitan micrófono ni modelos descargados.

## Estructura

| Carpeta / archivo | Contenido |
| --- | --- |
| `iniciar.py`, `api.py`, `orquestador.py` | arranque, API Flask y control de cada turno de conversación |
| `stt/`, `tts/`, `audio/` | voz a texto, texto a voz y captura del micrófono |
| `nlu/`, `recuperacion/`, `generacion/` | interpretación, búsqueda en las fichas y redacción con Qwen |
| `respuestas.py`, `memoria.py` | lógica de respuesta y memoria de la conversación |
| `registro.py` | registro anónimo de turnos |
| `datos/` | fichas de las 17 aves y textos de conocimiento |
| `interfaz/` | pantalla del kiosco (HTML, CSS, JS) |
| `evaluacion/` | consultas de prueba, evaluación y monitoreo |
| `tests/` | pruebas automáticas |

## Privacidad

El audio se procesa en el equipo y se descarta. La conversación se borra al salir o tras 90 s sin uso. El registro de turnos no contiene texto ni audio. Nada sale a internet.
