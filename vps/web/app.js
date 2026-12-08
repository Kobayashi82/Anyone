'use strict'
// Anyone: lista de partidas, nueva partida y chat. Textos en español dentro de t('…'); el inglés, en EN.
// Rutas por hash: #/ (lista), #/nueva, #/p/<id>. Se consulta al servidor cada pocos segundos (SSE en la fase 2).

const EN = {
  'Tus partidas': 'Your games',
  'Nueva partida': 'New game',
  'Aún no tienes partidas. Alguien está esperando a que contestes.': 'No games yet. Someone is waiting for you to answer.',
  'La IA inventa la historia desde cero. Puedes darle una idea o dejar que te sorprenda. De momento las partidas son en inglés.':
    'The AI makes up the story from scratch. You can give it an idea or let it surprise you. For now, games are in English.',
  '¿Qué te apetece? (opcional)': 'What are you in the mood for? (optional)',
  'Sorpréndeme. Por ejemplo: algo en el mar, con algo de misterio…': 'Surprise me. For example: something at sea, with some mystery…',
  'Tono': 'Tone', 'Equilibrado': 'Balanced', 'Más humor': 'More humor', 'Más drama': 'More drama',
  'El personaje puede morir': 'The character can die',
  'Duración (días de tiempo real)': 'Length (days of real time)', 'mínimo': 'minimum', 'máximo': 'maximum',
  'Cancelar': 'Cancel', 'Empezar': 'Start', 'Escribe…': 'Write…',
  'Abandonar la partida': 'Abandon the game',
  '¿Abandonar esta partida? No se puede deshacer.': 'Abandon this game? This cannot be undone.',
  'Creando la historia…': 'Creating the story…',
  'Inventando a alguien que necesita ayuda. Tarda un par de minutos.': 'Making up someone who needs help. It takes a couple of minutes.',
  'en el comunicador': 'at the communicator', 'no está en el comunicador': 'away from the communicator',
  'escribiendo…': 'typing…', 'terminada': 'ended', 'error al crearla': 'failed to create',
  'No está en el comunicador: leerá tus mensajes cuando vuelva.': "Away from the communicator: they'll read your messages when they're back.",
  'La partida ha terminado.': 'The game has ended.',
  'No se pudo crear la historia. Prueba con otra partida.': "The story couldn't be created. Try another game.",
  'PC disponible': 'PC available', 'PC apagado o sin conexión': 'PC off or unreachable',
  'PC ocupado (juego o GPU en uso)': 'PC busy (game or GPU in use)', 'PC con errores': 'PC with errors',
  'Estado del PC desconocido': 'PC status unknown',
  'La respuesta llegará cuando el PC esté libre.': 'The answer will arrive when the PC is free.',
  'ayer': 'yesterday', 'Tú': 'You', 'No se pudo enviar': "Couldn't send", 'Error': 'Error',
}

let idioma = localStorage.getItem('anyone-idioma') || (navigator.language.startsWith('es') ? 'es' : 'en')
const t = (s) => (idioma === 'en' && EN[s]) || s
const $ = (s) => document.querySelector(s)

async function api(ruta, opciones = {}) {
  const r = await fetch('api/' + ruta, {
    ...opciones,
    headers: opciones.body ? { 'Content-Type': 'application/json' } : {},
    body: opciones.body ? JSON.stringify(opciones.body) : undefined,
  })
  if (!r.ok) throw new Error(await r.text() || r.status)
  return r.json()
}

function aplicarTextos() {
  document.documentElement.lang = idioma
  document.querySelectorAll('[data-t]').forEach((el) => { el.textContent = t(el.dataset.t) })
  document.querySelectorAll('[data-tp]').forEach((el) => { el.placeholder = t(el.dataset.tp) })
  $('#idioma').textContent = idioma === 'es' ? 'EN' : 'ES'
}

function hora(ts) {
  const d = new Date(ts * 1000)
  const hoy = new Date()
  const hm = d.toLocaleTimeString(idioma, { hour: '2-digit', minute: '2-digit' })
  if (d.toDateString() === hoy.toDateString()) return hm
  const ayer = new Date(hoy - 864e5)
  if (d.toDateString() === ayer.toDateString()) return `${t('ayer')} ${hm}`
  return d.toLocaleDateString(idioma, { day: 'numeric', month: 'short' }) + ' ' + hm
}

// --- estado del PC ---------------------------------------------------------------------------------------------

const PC_TEXTO = {
  disponible: 'PC disponible', apagado: 'PC apagado o sin conexión', ocupado: 'PC ocupado (juego o GPU en uso)',
  error: 'PC con errores', desconocido: 'Estado del PC desconocido',
}
let estadoPc = 'desconocido'
async function pc() {
  try {
    const d = await api('pc')
    estadoPc = d.pc.estado
    const el = $('#pc')
    el.className = 'pc ' + estadoPc
    el.title = t(PC_TEXTO[estadoPc] || estadoPc)
  } catch { /* sin conexión: se reintenta */ }
}

// --- vistas ----------------------------------------------------------------------------------------------------

let temporizador = null
let partidaAbierta = null

function mostrar(vista) {
  for (const v of ['lista', 'nueva', 'chat']) $('#vista-' + v).hidden = v !== vista
  $('#atras').hidden = vista === 'lista'
  $('#marca').hidden = vista === 'chat'
  $('#cabecera-chat').hidden = vista !== 'chat'
  $('#menu').hidden = vista !== 'chat'
  clearTimeout(temporizador)
}

function estadoPartida(p) {
  if (p.estado === 'creando') return ['Creando la historia…', 'escribe']
  if (p.estado === 'terminada') return ['terminada', '']
  if (p.estado === 'error') return ['error al crearla', '']
  if (p.escribiendo) return ['escribiendo…', 'escribe']
  return p.en_comunicador ? ['en el comunicador', 'vivo'] : ['no está en el comunicador', '']
}

async function vistaLista() {
  mostrar('lista')
  partidaAbierta = null
  let lista = []
  try { lista = await api('partidas') } catch (e) { console.error(e) }
  const cont = $('#lista')
  cont.replaceChildren()
  for (const p of lista) {
    const [estado, clase] = estadoPartida(p)
    const b = document.createElement('button')
    b.className = 'tarjeta'
    b.innerHTML = `<div class="fila"><span class="titulo"></span><span class="cuando"></span></div>
      <div class="quien"><span class="nombre"></span><span class="chip ${clase}"></span></div>
      <div class="ultimo"></div>`
    b.querySelector('.titulo').textContent = p.titulo || t('Creando la historia…')
    b.querySelector('.cuando').textContent = p.ultimo ? hora(p.ultimo.enviado_at) : ''
    b.querySelector('.nombre').textContent = p.personaje
    b.querySelector('.chip').textContent = t(estado)
    b.querySelector('.ultimo').textContent = p.ultimo ? (p.ultimo.autor === 'jugador' ? t('Tú') + ': ' : '') + p.ultimo.texto : ''
    b.onclick = () => { location.hash = '#/p/' + p.id }
    cont.append(b)
  }
  $('#lista-vacia').hidden = lista.length > 0
  temporizador = setTimeout(vistaLista, 8000)
}

function vistaNueva() {
  mostrar('nueva')
  $('#form-nueva').reset()
  document.querySelectorAll('#tono button').forEach((b, i) => b.classList.toggle('activo', i === 0))
}

$('#tono').onclick = (e) => {
  if (e.target.dataset.v) document.querySelectorAll('#tono button').forEach((b) => b.classList.toggle('activo', b === e.target))
}

$('#form-nueva').onsubmit = async (e) => {
  e.preventDefault()
  const f = e.target
  const boton = f.querySelector('[type=submit]')
  boton.disabled = true
  try {
    const { id } = await api('partidas', {
      method: 'POST',
      body: {
        texto: f.texto.value, tono: $('#tono .activo').dataset.v, puede_morir: f.puede_morir.checked,
        duracion_min_dias: +f.duracion_min_dias.value, duracion_max_dias: +f.duracion_max_dias.value,
      },
    })
    location.hash = '#/p/' + id
  } catch (err) {
    alert(t('Error') + ': ' + err.message)
  } finally {
    boton.disabled = false
  }
}
$('#cancelar-nueva').onclick = () => { location.hash = '#/' }

// --- chat ------------------------------------------------------------------------------------------------------

let tras = 0              // hora de llegada del último mensaje mostrado
let vistos = new Set()    // ids ya mostrados (la consulta repite los de la misma hora)
let ultimoAutor = null

function añadirMensaje(m) {
  const cont = $('#mensajes')
  const d = document.createElement('div')
  d.className = `msg ${m.autor}` + (ultimoAutor && ultimoAutor !== m.autor ? ' otro-autor' : '')
  d.textContent = m.texto
  const h = document.createElement('span')
  h.className = 'hora'
  h.textContent = hora(m.enviado_at)
  d.append(h)
  cont.append(d)
  ultimoAutor = m.autor
}

async function vistaChat(id) {
  if (partidaAbierta !== id) {
    mostrar('chat')
    partidaAbierta = id
    tras = 0
    vistos = new Set()
    ultimoAutor = null
    $('#mensajes').replaceChildren()
    $('#chat-nombre').textContent = ''
    $('#chat-sub').textContent = ''
  }
  clearTimeout(temporizador)
  let p
  try {
    p = await api(`partidas/${id}?tras=${tras}`)
  } catch (e) {
    temporizador = setTimeout(() => vistaChat(id), 5000)
    return
  }
  if (partidaAbierta !== id) return
  const cont = $('#mensajes')
  const abajo = cont.scrollHeight - cont.scrollTop - cont.clientHeight < 80
  let nuevos = 0
  for (const m of p.mensajes) {
    if (vistos.has(m.id)) continue
    vistos.add(m.id)
    añadirMensaje(m)
    tras = Math.max(tras, m.enviado_at)
    nuevos++
  }
  if (abajo || nuevos) cont.scrollTop = cont.scrollHeight

  $('#chat-nombre').textContent = p.personaje || p.titulo || t('Creando la historia…')
  const [estado] = estadoPartida(p)
  $('#chat-sub').textContent = (p.titulo && p.personaje ? p.titulo + ' · ' : '') + t(estado)
  $('#escribiendo').hidden = !p.escribiendo

  let aviso = ''
  if (p.estado === 'creando') aviso = t('Inventando a alguien que necesita ayuda. Tarda un par de minutos.')
  else if (p.estado === 'terminada') aviso = t('La partida ha terminado.')
  else if (p.estado === 'error') aviso = t('No se pudo crear la historia. Prueba con otra partida.')
  else if (!p.en_comunicador) aviso = t('No está en el comunicador: leerá tus mensajes cuando vuelva.')
  else if (estadoPc === 'apagado' || estadoPc === 'ocupado') aviso = t('La respuesta llegará cuando el PC esté libre.')
  $('#aviso-chat').textContent = aviso
  $('#aviso-chat').hidden = !aviso
  $('#redactar').hidden = p.estado !== 'activa'

  // Más rápido mientras escribe o con mensajes a punto de llegar
  const pronto = p.escribiendo || p.estado === 'creando' || (p.proximo_en !== null && p.proximo_en < 10)
  temporizador = setTimeout(() => vistaChat(id), pronto ? 1500 : 4000)
}

$('#redactar').onsubmit = async (e) => {
  e.preventDefault()
  const caja = $('#texto')
  const texto = caja.value.trim()
  if (!texto || !partidaAbierta) return
  caja.value = ''
  ajustarCaja()
  try {
    await api(`partidas/${partidaAbierta}/mensajes`, { method: 'POST', body: { texto } })
    vistaChat(partidaAbierta)
  } catch (err) {
    caja.value = texto
    alert(t('No se pudo enviar') + ': ' + err.message)
  }
}

function ajustarCaja() {
  const c = $('#texto')
  c.style.height = 'auto'
  c.style.height = Math.min(c.scrollHeight, 140) + 'px'
}
$('#texto').addEventListener('input', ajustarCaja)
$('#texto').addEventListener('keydown', (e) => {
  // Intro envía en escritorio; Mayús+Intro, salto de línea. En el móvil, el botón.
  if (e.key === 'Enter' && !e.shiftKey && matchMedia('(pointer: fine)').matches) {
    e.preventDefault()
    $('#redactar').requestSubmit()
  }
})

// --- menú y navegación -------------------------------------------------------------------------------------------

$('#menu').onclick = () => { $('#hoja').hidden = false }
$('#cerrar-hoja').onclick = () => { $('#hoja').hidden = true }
$('#hoja').onclick = (e) => { if (e.target.id === 'hoja') $('#hoja').hidden = true }
$('#abandonar').onclick = async () => {
  $('#hoja').hidden = true
  if (!partidaAbierta || !confirm(t('¿Abandonar esta partida? No se puede deshacer.'))) return
  await api(`partidas/${partidaAbierta}/terminar`, { method: 'POST' })
  vistaChat(partidaAbierta)
}
$('#atras').onclick = () => { location.hash = '#/' }
$('#nueva').onclick = () => { location.hash = '#/nueva' }
$('#idioma').onclick = () => {
  idioma = idioma === 'es' ? 'en' : 'es'
  localStorage.setItem('anyone-idioma', idioma)
  api('yo/idioma', { method: 'POST', body: { idioma_ui: idioma } }).catch(() => {})
  aplicarTextos()
  pc()
  ruta()
}

function ruta() {
  const h = location.hash
  const m = h.match(/^#\/p\/(\d+)$/)
  if (m) return vistaChat(+m[1])
  if (h === '#/nueva') return vistaNueva()
  vistaLista()
}
addEventListener('hashchange', () => { partidaAbierta = null; ruta() })

aplicarTextos()
pc()
setInterval(pc, 15000)
ruta()
