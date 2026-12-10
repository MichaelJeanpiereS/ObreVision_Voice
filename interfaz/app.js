/* ObreVision Voice — interfaz del refugio de Quibar.
   Pantallas: inicio → consentimiento → conversación (chat + voz) | modo accesible | recorrido | evaluación.
   El servidor decide qué responder; esta página solo muestra, reproduce audio y pide turnos. */
'use strict';

const $ = (id) => document.getElementById(id);
const body = document.body;
const IMG = (pose) => `/estatico/img/quibar_${pose}.webp`;
const POSE = { sentado: 'sentado', quieto: 'sentado', hablando: 'hablando', escuchando: 'sentado', pensando: 'sentado',
  saludando: 'saludando', foto: 'foto', durmiendo: 'durmiendo', caminando: 'caminando' };

const S = {
  sesion: null, voz: false, accesible: false, estado: 'reposo', auto: false, enReposo: false,
  config: {}, ultimoTurno: 0, esperandoAudio: false, ocioso: null, consentimientoAcc: false,
  enviando: false, vistos: new Set(), turnos: 0,   // un envío a la vez; cada turno se muestra una sola vez
};
// Marca un turno como mostrado; devuelve false si ya estaba (evento repetido o reconexión del flujo).
function primeraVez(clave) {
  if (!clave) return true;
  if (S.vistos.has(clave)) return false;
  S.vistos.add(clave);
  if (S.vistos.size > 200) S.vistos.delete(S.vistos.values().next().value);
  return true;
}

/* ------------------------------------------------------------------ utilidades */
async function api(ruta, datos, metodo) {
  const op = { method: metodo || (datos ? 'POST' : 'GET'), headers: {} };
  if (datos) { op.headers['Content-Type'] = 'application/json'; op.body = JSON.stringify(datos); }
  const r = await fetch(ruta, op);
  let j = {};
  try { j = await r.json(); } catch (e) { /* 202 sin cuerpo */ }
  if (!r.ok && r.status !== 202) { const err = new Error(j.detalle || r.statusText); err.codigo = j.codigo; err.http = r.status; throw err; }
  return j;
}
function aviso(texto, ms = 3500) {
  const a = $('aviso'); a.textContent = texto; a.hidden = false;
  clearTimeout(aviso.t); aviso.t = setTimeout(() => { a.hidden = true; }, ms);
}
function el(tag, clase, texto) {
  const e = document.createElement(tag);
  if (clase) e.className = clase;
  if (texto != null) e.textContent = texto;
  return e;
}

/* ------------------------------------------------------------------ Quibar */
function quibar(anim) {
  const q = $('quibar');
  if (q.dataset.anim === anim) return;
  q.dataset.anim = anim;
  $('quibar-img').src = IMG(POSE[anim] || 'sentado');
}

/* Comportamiento sin uso (sin sesión): 50 s fotos, 90 s dormido. Un toque lo despierta. */
function reiniciarOcio() {
  clearTimeout(S.ocioso && S.ocioso.f); clearTimeout(S.ocioso && S.ocioso.d);
  if (S.sesion || S.accesible) return;
  if (['foto', 'durmiendo', 'caminando'].includes($('quibar').dataset.anim)) quibar('sentado');
  S.ocioso = {
    f: setTimeout(() => { if (!S.sesion) quibar('foto'); }, 50000),
    d: setTimeout(() => { if (!S.sesion) quibar('durmiendo'); }, 90000),
  };
}

/* ------------------------------------------------------------------ sonidos de estado */
let ctxAudio = null;
function earcon(tipo) {
  try {
    ctxAudio = ctxAudio || new (window.AudioContext || window.webkitAudioContext)();
    const t = ctxAudio.currentTime;
    const notas = { escucha: [660, 880], listo: [880, 660], error: [330, 247], toque: [740] }[tipo] || [600];
    notas.forEach((f, i) => {
      const o = ctxAudio.createOscillator(), g = ctxAudio.createGain();
      o.type = 'sine'; o.frequency.value = f;
      g.gain.setValueAtTime(0.0001, t + i * 0.13);
      g.gain.exponentialRampToValueAtTime(0.22, t + i * 0.13 + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, t + i * 0.13 + 0.12);
      o.connect(g).connect(ctxAudio.destination); o.start(t + i * 0.13); o.stop(t + i * 0.13 + 0.14);
    });
  } catch (e) { /* sin WebAudio */ }
}

/* ------------------------------------------------------------------ audio de Quibar */
const Voz = {
  cola: [], actual: null, sonando: false, alTerminar: null,
  encolar(frags) { frags.forEach((f) => this.cola.push(f)); if (!this.sonando) this.siguiente(); },
  siguiente() {
    const f = this.cola.shift();
    if (!f) { this.sonando = false; this.actual = null; const cb = this.alTerminar; this.alTerminar = null; finAudio(); if (cb) cb(); return; }
    this.sonando = true;
    if (f.audio_url) {
      const a = new Audio(f.audio_url); this.actual = a;
      a.onended = () => this.siguiente();
      a.onerror = () => this.sistema(f.texto);
      a.play().catch(() => this.sistema(f.texto));
    } else {
      this.sistema(f.texto);
    }
  },
  sistema(texto) {          // respaldo: voz del sistema operativo
    // Algunos WebView no tienen voces o nunca avisan el final: un reloj evita que Quibar se quede "hablando".
    let listo = false;
    const seguir = () => { if (listo) return; listo = true; clearTimeout(reloj); this.siguiente(); };
    const reloj = setTimeout(() => { try { speechSynthesis.cancel(); } catch (e) { /* */ } seguir(); }, Math.max(2500, 85 * texto.length));
    try {
      if (!('speechSynthesis' in window)) return;
      const u = new SpeechSynthesisUtterance(texto);
      u.lang = 'es-ES';
      const v = speechSynthesis.getVoices().find((x) => x.lang && x.lang.toLowerCase().startsWith('es'));
      if (v) u.voice = v;
      u.onend = seguir; u.onerror = seguir;
      this.actual = { pause() { listo = true; clearTimeout(reloj); speechSynthesis.cancel(); } };
      speechSynthesis.speak(u);
    } catch (e) { /* el reloj continúa */ }
  },
  callar() {
    this.cola = []; this.alTerminar = null;
    if (this.actual) { try { this.actual.pause(); } catch (e) { /* */ } }
    if ('speechSynthesis' in window) speechSynthesis.cancel();
    this.actual = null; this.sonando = false;
  },
};

/* Frases propias de la interfaz (consentimiento accesible, etc.) */
function decir(texto, despues) {
  Voz.callar();
  Voz.alTerminar = despues || null;
  Voz.encolar([{ texto, audio_url: `/api/tts/frase?texto=${encodeURIComponent(texto)}` }]);
}

function finAudio() {
  if (S.sesion && S.estado === 'hablando') api('/api/asistente/fin_audio', { sesion: S.sesion }).catch(() => {});
  if (S.sesion && S.voz && S.auto && !S.enReposo) setTimeout(() => { if (!Voz.sonando) pedirTurno(); }, 350);
  else if (S.sesion) mostrarEstado('reposo');
}

/* ------------------------------------------------------------------ estado visible */
// Estados del turno: esperando → escuchando → procesando audio → interpretando → (redactando) → hablando → esperando otra pregunta.
const TEXTOS = {
  reposo: ['Listo para tu pregunta', 'Toca el micrófono o escribe'],
  esperando: ['Esperando tu próxima pregunta', 'Toca el micrófono o escribe'],
  escuchando: ['Te escucho', 'Habla después de la señal'],
  transcribiendo: ['Procesando tu voz', 'Micrófono cerrado'],
  interpretando: ['Entendiendo tu pregunta', 'Micrófono cerrado'],
  generando: ['Preparando la respuesta', 'Micrófono cerrado'],
  resolviendo: ['Buscando la respuesta', 'Micrófono cerrado'],
  hablando: ['Quibar está hablando', 'Escucha la explicación'],
};
const ANIM = { reposo: 'quieto', esperando: 'quieto', escuchando: 'escuchando', transcribiendo: 'pensando', interpretando: 'pensando',
  generando: 'pensando', resolviendo: 'pensando', hablando: 'hablando' };

const CHIP = { reposo: 'Listo', esperando: 'Tu turno', escuchando: 'Te escucho', transcribiendo: 'Procesando', interpretando: 'Entendiendo',
  generando: 'Preparando', resolviendo: 'Buscando', hablando: 'Hablando' };

function mostrarEstado(estado, sub) {
  S.estado = estado;
  // Tras la primera respuesta, el reposo se muestra como "esperando tu próxima pregunta".
  const visible = estado === 'reposo' && S.sesion && S.turnos > 0 ? 'esperando' : estado;
  const [t, s] = TEXTOS[visible] || TEXTOS.reposo;
  $('pildora').dataset.estado = estado;
  $('pildora-titulo').textContent = t;
  $('pildora-sub').textContent = sub || (estado === 'reposo' && !S.voz ? 'Escribe tu pregunta' : s);
  $('estado-chip').dataset.estado = estado;
  $('chip-txt').textContent = CHIP[visible] || 'Listo';
  // El micrófono (en el chat y en el control flotante) solo aparece en sesiones con voz.
  const escuchando = estado === 'escuchando' ? '1' : '0';
  ['btn-mic', 'btn-hablar'].forEach((id) => { const b = $(id); b.hidden = !S.voz; b.dataset.escuchando = escuchando; });
  if (S.sesion) quibar(ANIM[estado] || 'quieto');
  if (S.accesible) {
    $('accesible').dataset.estado = estado;
    const acc = { reposo: ['Toca la pantalla para hablar', 'Quibar te espera'], escuchando: ['Escuchando por turnos', 'Señal sonora al iniciar la escucha'],
      transcribiendo: ['Procesando tu voz', 'Micrófono cerrado'], interpretando: ['Entendiendo tu pregunta', 'Micrófono cerrado'],
      generando: ['Preparando la respuesta', 'Micrófono cerrado'], resolviendo: ['Buscando la respuesta', 'Micrófono cerrado'],
      hablando: ['Quibar está hablando', 'Toca para detener el audio'] }[estado] || ['', ''];
    $('acc-estado').textContent = acc[0]; $('acc-sub').textContent = acc[1];
    if (estado === 'escuchando') $('acc-titulo').textContent = 'Quibar te escucha';
  }
}

/* ------------------------------------------------------------------ chat */
function abrirChat(abrir) {
  $('chat').hidden = !abrir;
  $('btn-abrir-flotante').hidden = abrir || !S.sesion;
  $('estado-chip').hidden = !abrir;
  // El control flotante (micrófono + estado) solo cuando el chat está oculto, abajo a la izquierda.
  $('pildora').hidden = abrir || !S.sesion || S.accesible;
  body.dataset.chat = abrir ? 'abierto' : 'cerrado';
  if (!abrir && S.sesion) {
    $('burbuja-titulo').textContent = S.voz ? 'Puedes seguir preguntándome.' : 'El chat está oculto.';
    $('burbuja-texto').textContent = S.voz ? 'Toca el micrófono para hablar.' : 'Tócalo arriba a la izquierda para seguir escribiendo.';
  }
  if (abrir && !S.voz) setTimeout(() => $('entrada').focus(), 50);
}
function agregar(nodo) {
  const m = $('mensajes'); m.appendChild(nodo); m.scrollTop = m.scrollHeight;
  while (m.children.length > 40) m.removeChild(m.firstChild);
}
function msgTexto(quien, texto, clase) {
  const d = el('div', `msg ${clase}`); d.appendChild(el('small', 'quien', quien)); d.appendChild(el('div', '', texto)); agregar(d); return d;
}
let msgSistema = null;
function sistema(titulo, texto) {
  if (!msgSistema || !msgSistema.isConnected) { msgSistema = msgTexto(titulo, texto, 'msg-sistema'); return; }
  msgSistema.querySelector('.quien').textContent = titulo; msgSistema.lastChild.textContent = texto;
}

function msgRespuesta(r) {
  if (msgSistema) { msgSistema.remove(); msgSistema = null; }
  const sinDatos = r.ruta === 'abstencion' || r.tipo === 'sin_datos';
  const d = el('div', `msg ${sinDatos ? 'msg-sin-datos' : 'msg-quibar'}`);
  d.appendChild(el('small', 'quien', 'Quibar'));
  if (sinDatos) d.appendChild(el('span', 'titulo', 'No tengo ese dato'));
  // La ficha (nombre, nombre científico y foto) solo cuando el servidor lo indica: ave nueva, foto pedida, al azar.
  const conFicha = r.ficha === undefined ? (r.tipo !== 'dialogo') : !!r.ficha;
  if (conFicha && r.nombres && r.nombres.length === 1 && !sinDatos) {
    d.appendChild(el('h3', '', r.nombres[0]));
    if (r.cientificos && r.cientificos[0]) d.appendChild(el('span', 'cientifico', r.cientificos[0]));
    if (r.imagen_url) { const i = el('img', 'especie'); i.onload = () => { const m = $('mensajes'); m.scrollTop = m.scrollHeight; }; i.src = r.imagen_url; i.alt = `Fotografía de ${r.nombres[0]}`; d.appendChild(i); }
  } else if (conFicha && r.nombres && r.nombres.length > 1 && !sinDatos) {
    // Comparación: una mini ficha por ave, lado a lado.
    const fila = el('div', 'fichas-par');
    r.nombres.forEach((nombre, k) => {
      const f = el('figure', 'ficha-mini');
      const src = (r.imagenes || [])[k];
      if (src) { const i = el('img', 'especie'); i.src = src; i.alt = `Fotografía de ${nombre}`; i.onload = () => { const m = $('mensajes'); m.scrollTop = m.scrollHeight; }; f.appendChild(i); }
      const cap = el('figcaption', '', nombre);
      if (r.cientificos && r.cientificos[k]) cap.appendChild(el('span', 'cientifico', r.cientificos[k]));
      f.appendChild(cap); fila.appendChild(f);
    });
    d.appendChild(fila);
  }
  d.appendChild(el('div', '', r.texto));
  if (r.origen) d.appendChild(el('span', 'origen', `Origen: ${r.origen}` + (r.ruta === 'generado' ? ' · redactado por el modelo' : '')));
  if (r.opciones && r.opciones.length) {
    const ops = el('div', 'opciones');
    r.opciones.forEach((o) => { const b = el('button', '', o.nombre); b.type = 'button'; b.onclick = () => enviarTexto(o.nombre); ops.appendChild(b); });
    d.appendChild(ops);
  }
  if (r.turno && r.tipo !== 'dialogo') {
    const b = el('button', 'no-era', 'No era lo que pregunté'); b.type = 'button';
    b.onclick = async () => {
      b.disabled = true; b.textContent = 'Gracias, lo anotamos para mejorar';
      try { await api('/api/asistente/reporte', { sesion: S.sesion, turno: r.turno }); } catch (e) { /* */ }
      sistema('Quibar', 'Prueba preguntarme con otras palabras o nombrando el ave.');
    };
    d.appendChild(b);
  }
  if (sinDatos) {
    const b = el('button', 'btn btn-teal otra', 'Hacer otra pregunta'); b.type = 'button';
    b.onclick = () => (S.voz ? pedirTurno() : $('entrada').focus()); d.appendChild(b);
  }
  agregar(d);
}

/* ------------------------------------------------------------------ sesión */
async function iniciarSesion({ voz, accesible }) {
  clearTimeout(S.ocioso && S.ocioso.f); clearTimeout(S.ocioso && S.ocioso.d);
  const r = await api('/api/asistente/sesion', { voz, accesible });
  Object.assign(S, { sesion: r.sesion, voz: r.voz, accesible, auto: voz, enReposo: false, turnos: 0 });
  if (voz && !r.voz) aviso('El micrófono está ocupado: puedes escribir tu pregunta.');
  body.dataset.pantalla = accesible ? 'accesible' : 'conversacion';
  $('btn-volver').textContent = accesible ? 'Salir del modo por voz' : 'Volver al observatorio';
  $('barra-titulo').textContent = accesible ? 'MODO ACCESIBLE POR VOZ' : 'EL REFUGIO DE QUIBAR';
  $('laterales').hidden = accesible; $('pildora').hidden = accesible; $('accesible').hidden = !accesible;
  $('mensajes').textContent = '';
  if (!accesible) {
    abrirChat(true);
    msgTexto('Quibar', r.saludo, 'msg-quibar');
    if (S.voz) msgTexto('Quibar', '¿Qué especie te gustaría conocer? Te escucho después de la señal.', 'msg-quibar');
  }
  setTimeout(() => avisarModelo(), 1200);
  quibar('saludando');
  S.estado = 'hablando';
  mostrarEstado('hablando');
  if (r.audio && r.audio.length) Voz.encolar(r.audio);
  else setTimeout(finAudio, 1500);
}

// El modelo tarda en cargar: se revisa al empezar y se avisa si Quibar quedara con frases fijas.
async function avisarModelo(intento = 0) {
  if (!S.sesion || S.accesible) return;
  try {
    const e = await api('/api/asistente/estado');
    S.modelos = e.modelos || {};
    const llm = S.modelos.llm || {};
    if (llm.estado === 'cargando' && intento < 6) { setTimeout(() => avisarModelo(intento + 1), 5000); return; }
    if (llm.estado !== 'listo') {
      // El detalle técnico queda en runtime/voice.log; al visitante solo se le explica qué cambia.
      sistema('Aviso', 'Hoy responderé con la información de mis fichas, en frases más cortas.');
      if (llm.detalle) console.info('Modelo de lenguaje:', llm.detalle);
    }
  } catch (err) { /* sin conexion con el servicio */ }
}

async function cerrarSesion(motivo) {
  Voz.callar();
  if (S.sesion) { try { await api('/api/asistente/cerrar', { motivo: motivo || 'usuario' }); } catch (e) { /* */ } }
  volverAlInicio();
}

function volverAlInicio() {
  Object.assign(S, { sesion: null, voz: false, accesible: false, auto: false, enReposo: false, consentimientoAcc: false });
  Voz.callar();
  body.dataset.pantalla = 'inicio'; body.dataset.chat = 'cerrado';
  ['chat', 'laterales', 'pildora', 'accesible', 'btn-abrir-flotante', 'recorrido', 'consentimiento'].forEach((i) => { $(i).hidden = true; });
  $('btn-volver').textContent = 'Volver al observatorio';
  $('barra-titulo').textContent = 'EL REFUGIO DE QUIBAR';
  $('acc-tarjeta').hidden = true;
  $('burbuja-titulo').textContent = '¡Bienvenido a mi refugio!';
  $('burbuja-texto').textContent = 'Soy Quibar, tu guía en Angostura.';
  quibar('sentado'); reiniciarOcio();
}

async function pedirTurno() {
  if (!S.sesion || !S.voz) return;
  Voz.callar(); S.enReposo = false; S.auto = true;
  earcon('escucha');
  try { await api('/api/asistente/turno', { sesion: S.sesion }); }
  catch (e) {
    if (e.http === 404) volverAlInicio();
    else if (e.http !== 409) aviso('No pude abrir el micrófono.');
  }
}

async function enviarTexto(texto) {
  texto = (texto || '').trim();
  if (!texto || !S.sesion || S.enviando) return;      // Enter + clic, o doble toque: un solo envío
  S.enviando = true;
  const cid = `c${Date.now().toString(36)}${Math.random().toString(36).slice(2, 7)}`;
  Voz.callar(); S.auto = false;
  msgTexto('Tú', texto, 'msg-tu');
  try { await api('/api/asistente/texto', { sesion: S.sesion, texto, cid }); }
  catch (e) { if (e.http === 404) { aviso('La sesión terminó por inactividad.'); volverAlInicio(); } else aviso('No pude responder ahora.'); }
  finally { S.enviando = false; }
}

/* ------------------------------------------------------------------ eventos del servidor */
function conectarEventos() {
  const es = new EventSource('/api/asistente/eventos');
  es.addEventListener('estado', (ev) => {
    const d = JSON.parse(ev.data);
    if (!S.sesion || (d.sesion && d.sesion !== S.sesion)) return;
    if (d.estado === 'hablando' || (d.estado === 'reposo' && Voz.sonando)) return;   // la página manda mientras suena
    mostrarEstado(d.estado);
    if (d.estado === 'transcribiendo') sistema('Reconocimiento de voz', 'Detecté el final de tu pregunta. Ahora estoy buscando la información.');
  });
  es.addEventListener('transcrito', (ev) => {
    const d = JSON.parse(ev.data);
    if (!S.sesion || !primeraVez(d.turno_id && `t:${d.turno_id}`)) return;
    if (msgSistema) { msgSistema.remove(); msgSistema = null; }
    msgTexto('Tú · pregunta transcrita', d.texto, 'msg-tu');
    if (S.accesible) { $('acc-tarjeta').hidden = false; $('acc-etiqueta').textContent = 'Última pregunta reconocida'; $('acc-texto').textContent = d.texto; }
  });
  es.addEventListener('resolucion', (ev) => {
    const d = JSON.parse(ev.data); const r = d.respuesta;
    if (!S.sesion) return;
    if (d.repetir) {
      if (S.accesible) { $('acc-titulo').textContent = '¿Puedes repetirlo?'; $('acc-tarjeta').hidden = false; $('acc-etiqueta').textContent = 'No alcancé a entenderte bien.'; $('acc-texto').textContent = 'Vuelve a hablar después de la señal.'; }
      else msgTexto('Quibar', r.texto, 'msg-quibar');
      return;
    }
    if (d.reposo) {
      S.enReposo = true;
      if (S.accesible) { $('acc-titulo').textContent = 'Toca la pantalla para seguir'; $('acc-tarjeta').hidden = true; }
      else msgTexto('Quibar', r.texto, 'msg-quibar');
      return;
    }
    if (r.repetida || !primeraVez(r.turno_id && `r:${r.turno_id}`)) return;
    S.turnos += 1;
    if (!S.accesible) msgRespuesta(r);
    else { $('acc-titulo').textContent = r.nombres && r.nombres.length === 1 ? r.nombres[0] : 'Quibar responde'; }
  });
  es.addEventListener('fragmento', (ev) => {
    if (!S.sesion) return;
    if (!Voz.sonando) mostrarEstado('hablando');
    Voz.encolar([JSON.parse(ev.data)]);
  });
  es.addEventListener('cancelado', () => { Voz.callar(); });
  es.addEventListener('error', (ev) => {
    if (!ev.data) return;                       // error de conexión del propio EventSource
    const d = JSON.parse(ev.data);
    earcon('error');
    const textos = { mic_no_disponible: 'No encuentro un micrófono en este equipo.', stt_no_disponible: 'Ahora no puedo escucharte por voz.',
      audio_ocupado: 'El audio lo está usando otro modo.', audio_expropiado: 'El modo accesible tomó el audio.',
      interno: 'Se me enredó esa pregunta.' };
    const t = textos[d.codigo] || 'Se me enredó algo.';
    S.auto = false;
    if (['mic_no_disponible', 'stt_no_disponible'].includes(d.codigo)) S.voz = false;
    if (S.accesible) decir(`${t} Mantén presionada la pantalla cinco segundos para volver.`);
    else { sistema('Aviso', `${t} Puedes escribir tu pregunta.`); mostrarEstado('reposo'); abrirChat(true); }
  });
  es.addEventListener('sesion_cerrada', (ev) => {
    const d = JSON.parse(ev.data);
    if (d.motivo === 'inactividad' && S.sesion) { volverAlInicio(); quibar('durmiendo'); }
  });
}

/* ------------------------------------------------------------------ recorrido */
async function abrirRecorrido() {
  if (!S.sesion) return;
  const lista = $('rec-lista'); lista.textContent = '';
  try {
    const { recorrido } = await api(`/api/asistente/recorrido?sesion=${S.sesion}`);
    if (!recorrido.length) lista.appendChild(el('li', 'rec-vacio', 'Aún no has hecho preguntas.'));
    recorrido.forEach((t) => {
      const li = el('li', t.ruta === 'abstencion' ? 'sin-datos' : '');
      li.appendChild(el('strong', '', t.pregunta));
      const det = t.ruta === 'abstencion' ? 'Sin datos suficientes' : t.ruta === 'aclaracion' ? 'Pidió aclaración'
        : `Respondida${t.especies.length ? ' · ' + t.especies.join(', ') : ''}${t.origen ? ' · ' + t.origen : ''}`;
      li.appendChild(el('small', '', det + (t.reportado ? ' · marcada «no era lo que pregunté»' : '')));
      lista.appendChild(li);
    });
  } catch (e) { lista.appendChild(el('li', 'rec-vacio', 'No pude leer el recorrido.')); }
  $('recorrido').hidden = false; $('btn-rec-cerrar').focus();
}

/* ------------------------------------------------------------------ evaluación */
async function abrirEvaluacion() {
  const g = $('eval-grilla'); g.textContent = ''; $('eval-sistema').textContent = 'Cargando…';
  $('evaluacion').hidden = false;
  let res = {}; let est = {};
  try { res = await api('/api/evaluacion'); } catch (e) { /* */ }
  try { est = await api('/api/asistente/estado'); } catch (e) { /* */ }
  const pct = (x) => (x == null ? null : `${x} %`);
  const fila = (titulo, meta, sub, valor, cumple) => {
    const c = el('div', 'eval-tarjeta');
    c.appendChild(el('h4', '', titulo)); c.appendChild(el('div', 'meta', meta)); c.appendChild(el('small', '', sub));
    c.appendChild(el('div', `res ${valor == null ? 'pendiente' : cumple ? 'cumple' : 'no-cumple'}`, `Resultado: ${valor == null ? 'pendiente' : valor}`));
    g.appendChild(c);
  };
  const hay = res.total != null;
  fila('Autonomía', '≥ 90 %', 'Consultas respondibles resueltas sin ayuda (requiere pruebas con personas)', null, false);
  fila('Exactitud factual', '≥ 95 %', `Cero especies equivocadas · ${hay ? res.correctas + '/' + res.total + ' consultas correctas' : 'sin prueba'}`,
    hay ? `${pct(res.exactitud_informativas_pct)} · ${res.especies_equivocadas} equivocadas` : null,
    res.exactitud_informativas_pct >= 95 && res.especies_equivocadas === 0);
  fila('Primer audio informativo', 'Mediana ≤ 5 s', 'P95 ≤ 8 s · desde el fin real de la pregunta (requiere micrófono y modelos)', null, false);
  fila('Abstención correcta', '≥ 90 %', 'Preguntas sin información disponible', hay ? pct(res.abstencion_correcta_pct) : null, res.abstencion_correcta_pct >= 90);
  fila('Abstención incorrecta', '≤ 10 %', 'Preguntas respondibles a las que no respondió', hay ? pct(res.abstencion_incorrecta_pct) : null, res.abstencion_incorrecta_pct <= 10);
  fila('Lógica de respuesta', 'diagnóstico', 'Mediana sin voz ni reconocimiento', hay ? `${res.latencia_mediana_ms} ms (P95 ${res.latencia_p95_ms} ms)` : null, true);
  const mod = est.modelos || {}; const dat = est.datos || {};
  const linea = (k, v) => `<b>${k}:</b> ${v}`;
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  $('eval-sistema').innerHTML = [
    linea('Prueba', esc(res.fecha ? `${res.fecha} · ${res.modelo || ''}` : 'sin ejecutar (python evaluacion/evaluar.py)')),
    linea('Datos', esc(`${dat.especies || 0} especies (${dat.con_ficha || 0} con ficha) · ${dat.documentos || 0} documentos · origen: ${dat.origen || '—'}`)),
    linea('Reconocimiento', esc(`${(mod.stt || {}).motor || '—'} ${(mod.stt || {}).detalle || ''}`)),
    linea('Voz', esc(`${(mod.tts || {}).motor || '—'} ${(mod.tts || {}).detalle || ''}`)),
    linea('Modelo de lenguaje', esc(`${(mod.llm || {}).estado || '—'} ${(mod.llm || {}).detalle || ''}`)),
    linea('Protocolo', '40 consultas de la IA · 3 participantes × 10 tareas por condición · muestra formativa, sin pretensión estadística'),
  ].join('<br>');
  $('eval-sub').textContent = 'Vista de pruebas · metas del preinforme · resultados de este equipo';
}

/* ------------------------------------------------------------------ pulsación larga (5 s) */
const Pulso = {
  t: null, x: 0, y: 0, inicio: 0,
  empezar(ev) {
    if (ev.target.closest('button, input, .chat, .velo, .laterales, .pildora')) return;
    this.x = ev.clientX; this.y = ev.clientY; this.inicio = Date.now();
    const a = $('anillo'); a.style.left = `${this.x}px`; a.style.top = `${this.y}px`;
    clearTimeout(this.mostrar); this.mostrar = setTimeout(() => { a.hidden = false; a.classList.remove('activo'); void a.offsetWidth; a.classList.add('activo'); }, 400);
    this.t = setTimeout(() => { this.cancelar(); this.largo = true; alternarAccesible(); }, 5000);
  },
  mover(ev) { if (this.t && Math.hypot(ev.clientX - this.x, ev.clientY - this.y) > 40) this.cancelar(); },
  cancelar() { clearTimeout(this.t); clearTimeout(this.mostrar); this.t = null; $('anillo').hidden = true; $('anillo').classList.remove('activo'); },
};

function alternarAccesible() {
  earcon('toque');
  if (S.accesible || body.dataset.pantalla === 'accesible') { cerrarSesion('salida_accesible'); return; }
  entrarAccesible();
}

async function entrarAccesible() {
  if (S.sesion) { try { await api('/api/asistente/cerrar', { motivo: 'cambio_accesible' }); } catch (e) { /* */ } S.sesion = null; }
  body.dataset.pantalla = 'accesible'; S.accesible = true; S.consentimientoAcc = true;
  ['chat', 'laterales', 'pildora', 'btn-abrir-flotante', 'consentimiento'].forEach((i) => { $(i).hidden = true; });
  $('accesible').hidden = false; $('accesible').dataset.estado = 'reposo';
  $('btn-volver').textContent = 'Salir del modo por voz';
  $('barra-titulo').textContent = 'MODO ACCESIBLE POR VOZ';
  $('acc-titulo').textContent = '¿Autorizas el micrófono?';
  $('acc-estado').textContent = 'Toca la pantalla una vez para aceptar';
  $('acc-sub').textContent = 'Mantén presionado 5 segundos para volver';
  quibar('saludando');
  decir('Modo accesible por voz. Para conversar con Quibar necesito usar el micrófono. Tu voz se procesa solo en este equipo y no se guarda. '
    + 'Toca la pantalla una vez para aceptar. Para volver, mantén presionada la pantalla cinco segundos.');
}

/* Toque corto en la escena */
function toqueCorto(ev) {
  if (Pulso.largo) { Pulso.largo = false; return; }
  if (ev.target.closest('.chat, .velo, .laterales, .pildora, .barra, .acciones-inicio')) return;
  if (body.dataset.pantalla === 'accesible') {
    if (S.consentimientoAcc && !S.sesion) { S.consentimientoAcc = false; Voz.callar(); iniciarSesion({ voz: true, accesible: true }); return; }
    if (!S.sesion) return;
    if (Voz.sonando || S.estado === 'hablando') { Voz.callar(); api('/api/asistente/detener', {}).catch(() => {}); setTimeout(pedirTurno, 400); return; }
    if (S.estado === 'reposo') pedirTurno();
    return;
  }
  if (ev.target.closest('#quibar') && !S.sesion) {
    quibar('saludando'); earcon('toque'); reiniciarOcio();
    $('burbuja-titulo').textContent = '¡Hola! ¿Conversamos?';
    $('burbuja-texto').textContent = 'Toca «Comenzar conversación» o mantén presionada la pantalla 5 segundos para el modo accesible.';
  } else if (!S.sesion) reiniciarOcio();
}

/* ------------------------------------------------------------------ enlaces de la interfaz */
function enlazar() {
  const escena = $('escena');
  escena.addEventListener('pointerdown', (e) => Pulso.empezar(e));
  escena.addEventListener('pointermove', (e) => Pulso.mover(e));
  ['pointerup', 'pointercancel', 'pointerleave'].forEach((n) => escena.addEventListener(n, () => Pulso.cancelar()));
  escena.addEventListener('click', toqueCorto);
  escena.addEventListener('contextmenu', (e) => e.preventDefault());

  $('btn-comenzar').onclick = () => { $('consentimiento').hidden = false; $('btn-aceptar').focus(); };
  $('btn-abrir-chat').onclick = () => iniciarSesion({ voz: false, accesible: false });
  $('btn-aceptar').onclick = () => { $('consentimiento').hidden = true; iniciarSesion({ voz: true, accesible: false }); };
  $('btn-texto').onclick = () => { $('consentimiento').hidden = true; iniciarSesion({ voz: false, accesible: false }); };
  $('btn-ocultar').onclick = () => abrirChat(false);
  $('btn-abrir-flotante').onclick = () => abrirChat(true);
  $('form-texto').onsubmit = (e) => { e.preventDefault(); const t = $('entrada').value; $('entrada').value = ''; enviarTexto(t); };
  $('btn-hablar').onclick = () => pedirTurno();
  $('btn-mic').onclick = () => pedirTurno();
  $('btn-detener').onclick = () => { S.auto = false; Voz.callar(); api('/api/asistente/detener', {}).catch(() => {}); mostrarEstado('reposo'); };
  $('btn-repetir').onclick = () => { S.auto = false; api('/api/asistente/repetir', { sesion: S.sesion }).catch(() => aviso('Aún no hay una respuesta para repetir.')); };
  $('btn-recorrido').onclick = abrirRecorrido;
  $('btn-rec-cerrar').onclick = () => { $('recorrido').hidden = true; };
  $('btn-rec-repetir').onclick = () => { $('recorrido').hidden = true; $('btn-repetir').click(); };
  $('btn-rec-borrar').onclick = async () => { try { await api('/api/asistente/borrar', { sesion: S.sesion }); } catch (e) { /* */ } $('mensajes').textContent = ''; abrirRecorrido(); };
  $('btn-rec-finalizar').onclick = () => cerrarSesion('usuario');
  $('btn-eval-cerrar').onclick = () => { $('evaluacion').hidden = true; if (location.hash === '#evaluacion') history.replaceState(null, '', '/'); };
  $('btn-volver').onclick = () => {
    if (S.accesible) { cerrarSesion('salida_accesible'); return; }
    if (S.config.url_volver) { cerrarSesion('volver').then(() => { location.href = S.config.url_volver; }); return; }
    cerrarSesion('volver');
  };
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { ['recorrido', 'evaluacion', 'consentimiento'].forEach((i) => { $(i).hidden = true; }); }
    if (e.ctrlKey && (e.key === 'e' || e.key === 'E')) { e.preventDefault(); abrirEvaluacion(); }
  });
  // Cinco toques sobre el logo de ObreVision abren la evaluación (pantallas táctiles sin teclado).
  let toques = 0, tt = null;
  $('logo-obv').addEventListener('click', () => { toques += 1; clearTimeout(tt); tt = setTimeout(() => { toques = 0; }, 1500); if (toques >= 5) { toques = 0; abrirEvaluacion(); } });
}

async function arrancar() {
  enlazar(); conectarEventos(); reiniciarOcio();
  if ('speechSynthesis' in window) speechSynthesis.getVoices();
  try {
    const e = await api('/api/asistente/estado');
    S.config = e.config || {};
    S.modelos = e.modelos || {};
    if (e.sesion) api('/api/asistente/cerrar', { motivo: 'recarga' }).catch(() => {});
  } catch (err) { aviso('No pude conectar con el servicio local de Quibar.'); }
  if (location.hash === '#evaluacion') abrirEvaluacion();
}
arrancar();
