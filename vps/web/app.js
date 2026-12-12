'use strict'
// Anyone: lista de partidas, nueva partida y chat. Textos en español dentro de t('…'); el inglés, en EN.
// Rutas por hash: #/ (lista), #/nueva, #/p/<id>. El chat recibe todo por SSE (api/partidas/<id>/eventos) mientras
// la página está visible; oculta, lo cierra y los mensajes llegan como aviso (Web Push) si están activados.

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
  'Velocidad del tiempo': 'Speed of time', 'Tiempo real': 'Real time',
  'Si se va una hora, a 2× vuelve en media hora de las tuyas.': 'If they leave for an hour, at 2× they are back in half an hour of yours.',
  'Horas de silencio (no te escribe por su cuenta)': "Quiet hours (they won't text you on their own)",
  'desde': 'from', 'hasta': 'to',
  'Duración (días de tiempo real)': 'Length (days of real time)', 'mínimo': 'minimum', 'máximo': 'maximum',
  'Cancelar': 'Cancel', 'Empezar': 'Start', 'Escribe…': 'Write…',
  'Abandonar la partida': 'Abandon the game',
  '¿Abandonar esta partida? No se puede deshacer.': 'Abandon this game? This cannot be undone.',
  'Creando la historia…': 'Creating the story…',
  'Inventando a alguien que necesita ayuda. Tarda un par de minutos.': 'Making up someone who needs help. It takes a couple of minutes.',
  'Esperando a que el PC esté libre para crear la historia.': 'Waiting for the PC to be free to create the story.',
  'en el comunicador': 'at the communicator', 'no está en el comunicador': 'away from the communicator',
  'sin señal': 'no signal',
  'escribiendo…': 'typing…', 'terminada': 'ended', 'error al crearla': 'failed to create',
  'No está en el comunicador: leerá tus mensajes cuando vuelva.': "Away from the communicator: they'll read your messages when they're back.",
  'No está escuchando: lo que escribas ahora no le llegará.': "Nobody is listening: what you write now won't reach them.",
  'Se ha cortado la señal. Le llegará lo que escribas cuando vuelva.': "The signal dropped. What you write will reach them when it's back.",
  'Se ha cortado la señal': 'The signal dropped',
  'La partida ha terminado.': 'The game has ended.',
  'No se pudo crear la historia. Prueba con otra partida.': "The story couldn't be created. Try another game.",
  'La respuesta llegará cuando el PC esté libre.': 'The answer will arrive when the PC is free.',
  'nadie escuchaba': 'nobody was listening',
  'enviado': 'sent', 'recibido': 'delivered', 'leído': 'read',
  'Los mensajes largos se parten en trozos de': 'Long messages are split into pieces of', 'caracteres': 'characters',
  'ayer': 'yesterday', 'Tú': 'You', 'No se pudo enviar': "Couldn't send", 'Error': 'Error',
  'Activa los avisos para enterarte cuando te escriba.': 'Turn on notifications to know when they text you.',
  'Activar avisos': 'Turn on notifications', 'Avisos activados en este dispositivo.': 'Notifications on for this device.',
  'Desactivar': 'Turn off', 'Probar': 'Test', 'Ajustes': 'Settings', 'Idioma': 'Language', 'Avisos': 'Notifications',
  'App': 'App', 'Has entrado como': 'Signed in as', 'Ajustes de Android': 'Android settings',
  'Cambia la página, las conversaciones (también lo ya hablado) y los avisos.':
    'Changes the page, the conversations (including what was already said) and the notifications.',
  'Si los avisos no llegan con la app cerrada (Xiaomi): inicio automático activado y batería sin restricciones.':
    "If notifications don't arrive with the app closed (Xiaomi): turn on autostart and set battery to no restrictions.",
  'Hay una versión nueva de la app': 'There is a new version of the app', 'Actualizar': 'Update', 'Versión': 'Version',
  'Hay una versión nueva': 'There is a new version', 'Es la última.': "It's the latest.",
  'Buscar actualizaciones': 'Check for updates', 'Descargando la versión': 'Downloading version',
  'Android te pedirá confirmar la instalación.': 'Android will ask you to confirm the installation.',
  'Permite que Anyone instale apps (la pantalla que se ha abierto) y vuelve a pulsar «Actualizar».':
    'Allow Anyone to install apps (on the screen that just opened) and tap «Update» again.',
  'Avisos activados en este móvil.': 'Notifications on for this phone.',
  'Las notificaciones de Anyone están desactivadas en Android.': "Anyone's notifications are turned off in Android.",
  'Los avisos están bloqueados para esta página: actívalos en los ajustes del navegador.':
    'Notifications are blocked for this page: allow them in the browser settings.',
  'Para recibir avisos, abre Anyone en su propia pestaña.': 'To get notifications, open Anyone in its own tab.',
  'Abrir': 'Open',
  'En iPhone, los avisos solo funcionan con la página añadida a la pantalla de inicio.':
    'On iPhone, notifications only work with the page added to the home screen.',
  'Enviado. Debería llegar en unos segundos.': 'Sent. It should arrive in a few seconds.',
  'No hay ningún dispositivo con avisos.': 'No device has notifications on.',
  'Fin de la historia': 'The end', 'Ver la historia': 'See the story', 'Continuar la historia': 'Continue the story',
  'Ir a la continuación': 'Go to the sequel', 'Abandonada': 'Abandoned', 'La historia completa': 'The whole story',
  'Lo que solo sabía el Director. El texto está en inglés, como la partida.':
    'What only the Director knew. The text is in English, like the game.',
  'Día': 'Day', 'salud': 'health', 'La premisa': 'The premise', 'Objetivo final': 'Final goal',
  'El personaje': 'The character', 'Rasgo': 'Trait', 'Defecto': 'Flaw', 'Los secretos': 'The secrets',
  'Nunca se llegó a concretar.': 'It was never decided.', 'lo descubrió': 'they found out', 'nunca lo supo': 'they never knew',
  'Anyone está parado': 'Anyone is on hold',
  'El proyecto queda en pausa hasta que haya un modelo de IA local que sepa llevar bien una historia y una conversación.': 'The project is paused until there is a local AI model that can carry a story and a conversation well.',
  'Las partidas siguen aquí y se pueden leer, pero nadie va a contestar y no se crean historias nuevas.': 'The games are still here to read, but nobody will answer and no new stories are created.',
  'Ver lo que hay': 'Look around anyway',
  'Reglas del mundo': 'World rules', 'Lugares': 'Places', 'El comunicador': 'The communicator', 'Tu papel': 'Your role',
  'Semillas': 'Seeds', 'dio fruto': 'paid off', 'no llegó a usarse': 'never used', 'Hilos sin cerrar': 'Loose threads',
  'Finales posibles': 'Possible endings', 'Lo que pasó': 'What happened', 'Los dados': 'The dice',
  'Salió bien': 'Worked', 'A medias': 'Partly', 'Salió mal': 'Went wrong', 'Notas del Director': "Director's notes",
  'Continuación de': 'Sequel to', 'Ver la anterior': 'See the previous one',
  'rescate': 'rescue', 'salvarse_solo': 'saved themselves', 'muerte': 'death', 'final_abierto': 'open ending',
  'agridulce': 'bittersweet',
  'Compartir': 'Share', 'Enlace para compartir': 'Share link', 'Borrar la partida': 'Delete the game',
  '¿Borrar esta partida? Desaparece del todo (también su enlace compartido). No se puede deshacer.':
    'Delete this game? It is gone for good (its share link too). This cannot be undone.',
  'Quien tenga este enlace puede leer la conversación (y la historia completa cuando termine), sin entrar con tu cuenta y sin poder escribir.':
    'Anyone with this link can read the conversation (and the whole story once it ends), without your account and without writing.',
  'Copiar el enlace': 'Copy the link', 'Copiado': 'Copied', 'Dejar de compartir': 'Stop sharing', 'Cerrar': 'Close',
  '¿Dejar de compartir? El enlace dejará de funcionar.': 'Stop sharing? The link will stop working.',
  'Partida compartida: solo lectura.': 'Shared game: read only.',
  'Entrar': 'Sign in', 'Usuario': 'Username', 'Contraseña': 'Password',
  '¿No tienes cuenta? Hace falta una invitación de quien lleva Anyone.': "No account? You need an invitation from whoever runs Anyone.",
  'Te han invitado': "You're invited", 'Elige un usuario': 'Choose a username', 'Elige una contraseña': 'Choose a password',
  'De 3 a 24 letras o números (sin espacios; vale «.», «_» y «-»).': 'From 3 to 24 letters or digits (no spaces; «.», «_» and «-» are fine).',
  'Al menos 8 caracteres.': 'At least 8 characters.', 'Crear la cuenta': 'Create the account',
  'Esta invitación no existe, ya se usó o ha caducado. Pide otra.': "This invitation doesn't exist, was already used or has expired. Ask for another one.",
  'Te invita': 'Invited by',
  'Ponte una contraseña: sin ella no podrás volver a entrar.':
    "Set a password: without it you won't be able to sign in again.",
  'La actual': 'Current one', 'La nueva': 'New one', 'Guardar': 'Save', 'Guardada.': 'Saved.', 'Guardado.': 'Saved.',
  'Tu nombre de usuario (al entrar da igual mayúsculas o minúsculas)': 'Your username (case does not matter when signing in)',
  'Invitaciones': 'Invitations', 'Cada enlace sirve para crear una cuenta, una sola vez, durante 7 días.':
    'Each link creates one account, once, within 7 days.',
  'Crear una invitación': 'Create an invitation', 'Personas': 'People', 'Cerrar sesión': 'Sign out',
  'Copiar': 'Copy', 'Quitar': 'Remove', 'caduca': 'expires', 'partidas': 'games', 'en marcha': 'running',
  'administrador': 'admin', 'Puedes tener': 'You can have', 'partidas en marcha a la vez.': 'games running at once.',
  'Tu cuenta': 'Your account',
  'Cambiar el usuario': 'Change username', 'Cambiar la contraseña': 'Change password',
  'Editar': 'Edit', 'Cambiar el nombre': 'Change the name', 'Poner la contraseña': 'Set the password',
  'Contraseña nueva (cierra sus sesiones)': 'New password (signs them out)',
  'Quitar el acceso': 'Revoke access', 'Devolver el acceso': 'Restore access', 'sin acceso': 'no access',
  'Borrar la cuenta y sus datos': 'Delete the account and its data',
  '¿Quitarle el acceso? Se cierran sus sesiones y sus partidas en marcha se pausan hasta que se lo devuelvas.':
    'Revoke their access? Their sessions are closed and their running games pause until you restore it.',
  '¿Borrar la cuenta y todas sus partidas? No se puede deshacer.':
    'Delete the account and all their games? This cannot be undone.',
  'cuenta creada': 'account created',
}
const FINALES = { rescate: 'rescate', salvarse_solo: 'salvarse_solo', muerte: 'muerte', final_abierto: 'final_abierto', agridulce: 'agridulce' }
const FINALES_ES = { salvarse_solo: 'se salvó solo', final_abierto: 'final abierto' }
const nombreFinal = (tipo) => (idioma === 'es' ? FINALES_ES[tipo] || tipo : t(FINALES[tipo] || tipo))

let idioma = localStorage.getItem('anyone-idioma') || (navigator.language.startsWith('es') ? 'es' : 'en')
const t = (s) => (idioma === 'en' && EN[s]) || s
const $ = (s) => document.querySelector(s)

// Enlace compartido (…/c/<clave>, sin Authelia): la misma página, solo lectura, de una sola partida. El servidor
// pone la clave en window.COMPARTIDA; los datos salen de c/api/<clave> (sondeo, sin SSE).
const COMPARTIDA = window.COMPARTIDA || null
const rutaApi = (ruta) => (COMPARTIDA ? `api/${COMPARTIDA}` + (ruta.includes('?') ? ruta.slice(ruta.indexOf('?')) : '')
  : 'api/' + ruta)

async function api(ruta, opciones = {}) {
  const r = await fetch(rutaApi(ruta), {
    ...opciones,
    headers: opciones.body ? { 'Content-Type': 'application/json' } : {},
    body: opciones.body ? JSON.stringify(opciones.body) : undefined,
  })
  if (r.status === 401 && !COMPARTIDA && !['entrar', 'registro'].includes(vistaActual)) {
    // Sin sesión: a entrar, y luego de vuelta aquí
    sessionStorage.setItem('anyone-volver', location.hash)
    location.hash = '#/entrar'
  }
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

let estadoPc = 'desconocido'
function ponerPc(estado) {
  // Ya no se enseña en la cabecera (lo pidió el usuario): solo decide el aviso «la respuesta llegará cuando…»
  estadoPc = estado
}
async function pc() {
  try { ponerPc((await api('pc')).pc.estado) } catch { /* sin conexión: se reintenta */ }
}

// --- vistas ----------------------------------------------------------------------------------------------------

let temporizador = null
let yo = null             // la cuenta (api/yo); null sin sesión
let partidaAbierta = null
let vistaActual = 'lista'

function mostrar(vista) {
  vistaActual = vista
  for (const v of ['lista', 'nueva', 'chat', 'historia', 'entrar', 'registro', 'cuenta']) $('#vista-' + v).hidden = v !== vista
  $('#atras').hidden = ['lista', 'entrar', 'registro'].includes(vista) || (COMPARTIDA && vista === 'chat')
  $('#cuenta').hidden = vista !== 'lista' || !yo
  $('#marca').hidden = vista === 'chat'
  $('#cabecera-chat').hidden = vista !== 'chat'
  $('#menu').hidden = vista !== 'chat' || !!COMPARTIDA
  clearTimeout(temporizador)
  if (vista !== 'chat') cerrarCanal()
  if (vista !== vistaAntes) document.querySelectorAll('.hoja').forEach((h) => { h.hidden = true })  // otra página: sin hojas
  vistaAntes = vista
}
let vistaAntes = null

function estadoPartida(p) {
  if (p.estado === 'creando') return ['Creando la historia…', 'escribe']
  if (p.estado === 'terminada') return [p.final ? nombreFinal(p.final) : 'terminada', '']
  if (p.estado === 'error') return ['error al crearla', '']
  if (p.escribiendo) return ['escribiendo…', 'escribe']
  if (p.sin_senal) return ['sin señal', '']
  return p.en_comunicador ? ['en el comunicador', 'vivo'] : ['no está en el comunicador', '']
}

const SISTEMA = { sin_senal: 'Se ha cortado la señal', fin: 'Fin de la historia' }
// Lo del personaje va en inglés y en español (si ya está traducido): se enseña el idioma elegido en la web
const textoMensaje = (m) => (m.autor === 'sistema' ? t(SISTEMA[m.texto] || m.texto)
  : idioma === 'es' && m.texto_es ? m.texto_es : m.texto)

async function vistaLista() {
  mostrar('lista')
  partidaAbierta = null
  avisoLista()
  let lista = []
  try { lista = await api('partidas') } catch (e) { console.error(e) }
  // Mientras llegaba la respuesta se pasó a otra vista (sin sesión: a «entrar»): ni pintar ni volver a programarse,
  // o a los 8 s la lista vacía taparía el formulario de entrar
  if (vistaActual !== 'lista') return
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
    b.querySelector('.ultimo').textContent = p.ultimo ? (p.ultimo.autor === 'jugador' ? t('Tú') + ': ' : '') + textoMensaje(p.ultimo) : ''
    b.onclick = () => { location.hash = '#/p/' + p.id }
    cont.append(b)
  }
  $('#lista-vacia').hidden = lista.length > 0
  temporizador = setTimeout(vistaLista, 8000)
}

// --- nueva partida ---------------------------------------------------------------------------------------------

function vistaNueva() {
  mostrar('nueva')
  $('#form-nueva').reset()
  for (const id of ['#tono', '#velocidad']) {
    document.querySelectorAll(id + ' button').forEach((b, i) => b.classList.toggle('activo', i === 0))
  }
  $('#horas-silencio').hidden = false
}

for (const id of ['#tono', '#velocidad']) {
  $(id).onclick = (e) => {
    if (e.target.dataset.v) document.querySelectorAll(id + ' button').forEach((b) => b.classList.toggle('activo', b === e.target))
  }
}
$('#form-nueva').silencio.onchange = (e) => { $('#horas-silencio').hidden = !e.target.checked }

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
        velocidad: +$('#velocidad .activo').dataset.v,
        silencio: f.silencio.checked ? {
          desde: f.silencio_desde.value, hasta: f.silencio_hasta.value,
          zona: Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC',
        } : null,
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
let vistos = new Map()    // id → elemento (la consulta repite los de la misma hora; las marcas cambian)
let ultimoAutor = null
let canal = null          // EventSource abierto
let partida = null        // lo último que se sabe de la partida abierta

const MARCAS = { enviado: '✓', recibido: '✓✓', leido: '✓✓' }
const MARCAS_TITULO = { enviado: 'enviado', recibido: 'recibido', leido: 'leído' }

function ponerMarca(el, marca) {
  const span = el.querySelector('.marca')
  if (!span || !marca || span.dataset.m === marca) return
  span.dataset.m = marca
  span.className = 'marca ' + marca
  span.textContent = marca === 'perdido' ? t('nadie escuchaba') : MARCAS[marca]
  span.title = MARCAS_TITULO[marca] ? t(MARCAS_TITULO[marca]) : ''
  el.classList.toggle('perdido', marca === 'perdido')
}

function añadirMensaje(m) {
  const cont = $('#mensajes')
  const d = document.createElement('div')
  d.className = `msg ${m.autor}` + (ultimoAutor && ultimoAutor !== m.autor ? ' otro-autor' : '')
  d.textContent = textoMensaje(m)
  const h = document.createElement('span')
  h.className = 'hora'
  h.textContent = hora(m.enviado_at)
  if (m.autor === 'jugador') {
    const marca = document.createElement('span')
    marca.className = 'marca'
    h.append(marca)
  }
  if (m.autor !== 'sistema') d.append(h)
  cont.append(d)
  ponerMarca(d, m.marca)
  ultimoAutor = m.autor
  return d
}

let sondeo = null         // enlace compartido: temporizador de la consulta periódica

function cerrarCanal() {
  if (canal) { canal.close(); canal = null }
  clearTimeout(sondeo)
  sondeo = null
}

async function sondear(id) {
  // Enlace compartido: sin SSE (es de solo lectura y no cuenta como «mirada»); cada pocos segundos lo nuevo
  try {
    const p = await api(`partidas/${id}?tras=${tras}`)
    if (partidaAbierta === id) pintarChat(id, p)
  } catch (e) { console.error(e) }
  if (partidaAbierta === id && !document.hidden) sondeo = setTimeout(() => sondear(id), 5000)
}

function abrirCanal(id) {
  cerrarCanal()
  if (document.hidden) return
  if (COMPARTIDA) { sondear(id); return }
  canal = new EventSource(`api/partidas/${id}/eventos?tras=${tras}`)
  canal.onmessage = (e) => { if (partidaAbierta === id) pintarChat(id, JSON.parse(e.data)) }
  canal.onerror = () => {
    // El navegador reintenta solo; si lo dio por perdido (p. ej. tras el login de Authelia), se reabre
    if (canal && canal.readyState === EventSource.CLOSED) {
      clearTimeout(temporizador)
      temporizador = setTimeout(() => { if (partidaAbierta === id) abrirCanal(id) }, 5000)
    }
  }
}

document.addEventListener('visibilitychange', () => {
  // Oculta: se cierra el canal y el servidor manda los mensajes como aviso. Visible: se reabre.
  if (partidaAbierta === null) return
  if (document.hidden) cerrarCanal()
  else abrirCanal(partidaAbierta)
})

function vistaChat(id) {
  mostrar('chat')
  partidaAbierta = id
  partida = null
  tras = 0
  vistos = new Map()
  ultimoAutor = null
  $('#mensajes').replaceChildren()
  $('#chat-nombre').textContent = ''
  $('#chat-sub').textContent = ''
  $('#aviso-chat').hidden = true
  $('#escribiendo').hidden = true
  $('#redactar').hidden = true
  abrirCanal(id)
}

function pintarChat(id, p) {
  partida = p
  const cont = $('#mensajes')
  const abajo = cont.scrollHeight - cont.scrollTop - cont.clientHeight < 80
  let nuevos = 0
  for (const m of p.mensajes) {
    if (vistos.has(m.id)) continue
    vistos.set(m.id, añadirMensaje(m))
    tras = Math.max(tras, m.enviado_at)
    nuevos++
  }
  for (const [mid, marca] of Object.entries(p.marcas || {})) {
    const el = vistos.get(+mid)
    if (el) ponerMarca(el, marca)
  }
  if (abajo || nuevos) cont.scrollTop = cont.scrollHeight
  if (p.pc) ponerPc(p.pc)
  const ocultaCaja = $('#redactar').hidden

  $('#chat-nombre').textContent = p.personaje || p.titulo || t('Creando la historia…')
  const [estado] = estadoPartida(p)
  $('#chat-sub').textContent = (p.titulo && p.personaje ? p.titulo + ' · ' : '') + t(estado)
  $('#escribiendo').hidden = !p.escribiendo

  let aviso = ''
  if (p.estado === 'creando') {
    aviso = p.esperando_pc ? t('Esperando a que el PC esté libre para crear la historia.')
      : t('Inventando a alguien que necesita ayuda. Tarda un par de minutos.')
  } else if (p.estado === 'terminada') aviso = t('La partida ha terminado.')
  else if (p.estado === 'error') aviso = t('No se pudo crear la historia. Prueba con otra partida.')
  else if (p.sin_senal) aviso = p.canal.mecanica === 'directo' ? t('No está escuchando: lo que escribas ahora no le llegará.')
    : t('Se ha cortado la señal. Le llegará lo que escribas cuando vuelva.')
  else if (!p.en_comunicador) aviso = p.canal.mecanica === 'directo' ? t('No está escuchando: lo que escribas ahora no le llegará.')
    : t('No está en el comunicador: leerá tus mensajes cuando vuelva.')
  else if (p.esperando_pc || estadoPc === 'apagado' || estadoPc === 'ocupado') aviso = t('La respuesta llegará cuando el PC esté libre.')
  if (COMPARTIDA && p.estado !== 'terminada') aviso = t('Partida compartida: solo lectura.')
  $('#aviso-chat').textContent = aviso
  $('#aviso-chat').hidden = !aviso
  $('#redactar').hidden = p.estado !== 'activa' || !!COMPARTIDA
  const h = p.historia
  $('#fin').hidden = !h
  if (h) {
    $('#continuar').hidden = COMPARTIDA || (!h.final && !h.siguiente)
    $('#continuar').textContent = t(h.siguiente ? 'Ir a la continuación' : 'Continuar la historia')
  }
  $('#menu-historia').hidden = !h
  $('#abandonar').hidden = p.estado === 'terminada'
  $('#compartir').hidden = p.estado === 'creando' || p.estado === 'error'
  $('#compartir').textContent = t(p.compartir ? 'Enlace para compartir' : 'Compartir')
  if (ocultaCaja && !$('#redactar').hidden) ajustarCaja()  // oculta no se puede medir: al aparecer
  contar()
}

$('#ver-historia').onclick = () => { location.hash = `#/p/${partidaAbierta}/historia` }
$('#menu-historia').onclick = () => irDesdeHoja('#hoja', `#/p/${partidaAbierta}/historia`)
$('#continuar').onclick = async () => {
  const h = partida?.historia
  if (h?.siguiente) { location.hash = '#/p/' + h.siguiente; return }
  $('#continuar').disabled = true
  try {
    const { id } = await api(`partidas/${partidaAbierta}/continuar`, { method: 'POST' })
    location.hash = '#/p/' + id
  } catch (err) {
    alert(t('Error') + ': ' + err.message)
  } finally {
    $('#continuar').disabled = false
  }
}

// --- la historia completa (al terminar) ---------------------------------------------------------------------------

function el(etiqueta, clase, texto) {
  const e = document.createElement(etiqueta)
  if (clase) e.className = clase
  if (texto !== undefined && texto !== null) e.textContent = texto
  return e
}

function bloque(titulo, ...hijos) {
  const s = el('section', 'bloque')
  s.append(el('h2', '', t(titulo)), ...hijos.filter(Boolean))
  return s
}

function lista(cosas, pinta = (x) => x) {
  const ul = el('ul')
  for (const c of cosas) {
    const li = el('li')
    const r = pinta(c)
    if (typeof r === 'string') li.textContent = r
    else li.append(...r)
    ul.append(li)
  }
  return ul
}

async function vistaHistoria(id) {
  mostrar('historia')
  partidaAbierta = null
  const cont = $('#historia')
  cont.replaceChildren()
  let p
  try { p = await api('partidas/' + id) } catch (e) { cont.append(el('p', 'nota', e.message)); return }
  $('#vista-historia').dataset.id = id
  const h = p.historia
  if (!h) { location.hash = '#/p/' + id; return }
  const b = h.biblia
  const pe = b.personaje || {}
  cont.append(el('p', 'nota', t('La historia completa')), el('h1', '', b.titulo))
  if (h.anterior && !COMPARTIDA) {  // la anterior no está compartida
    const a = el('a', 'enlace', t('Ver la anterior'))
    a.href = `#/p/${h.anterior}/historia`
    const linea = el('p', 'nota', t('Continuación de') + ' · ')
    linea.append(a)
    cont.append(linea)
  }
  const fin = el('div', 'final ' + (h.final?.tipo || 'abandonada'))
  fin.append(el('div', 'final-tipo', h.final ? nombreFinal(h.final.tipo) : t('Abandonada')))
  if (h.final) fin.append(el('p', '', h.final.escena), el('p', 'nota', h.final.motivo))
  fin.append(el('p', 'nota', `${t('Día')} ${h.dia ?? '?'} · ${t('salud')} ${h.salud ?? '?'}/100`))
  cont.append(fin, el('p', 'nota', t('Lo que solo sabía el Director. El texto está en inglés, como la partida.')))

  cont.append(bloque('La premisa', el('p', '', b.premisa), el('p', 'nota', t('Objetivo final') + ': ' + b.objetivo_final)))
  cont.append(bloque('El personaje',
    el('p', 'destacado', [pe.nombre, pe.edad, pe.oficio, pe.origen].filter(Boolean).join(' · ')),
    el('p', 'nota', `${t('Rasgo')}: ${pe.rasgo} · ${t('Defecto')}: ${pe.defecto}`),
    el('p', '', pe.trasfondo)))
  cont.append(bloque('Los secretos', lista(b.secretos || [], (s) => {
    const r = [el('span', 'nota', s.vago), el('br')]
    r.push(el('span', '', s.concretado || t('Nunca se llegó a concretar.')))
    if (s.concretado) r.push(el('span', 'chip', t(s.revelado ? 'lo descubrió' : 'nunca lo supo')))
    return r
  })))
  if (h.resumen) cont.append(bloque('Lo que pasó', el('p', '', h.resumen)))
  cont.append(bloque('Semillas', lista(h.semillas, (s) => [el('span', '', s.texto + ' '), el('span', 'chip', t(s.usada ? 'dio fruto' : 'no llegó a usarse'))])))
  if (h.hilos_abiertos.length) cont.append(bloque('Hilos sin cerrar', lista(h.hilos_abiertos, (x) => x.texto)))
  const d = h.tiradas || {}
  cont.append(bloque('Los dados', el('p', '', `${t('Salió bien')}: ${d.exito || 0} · ${t('A medias')}: ${d.parcial || 0} · ${t('Salió mal')}: ${d.fallo || 0}`)))
  cont.append(bloque('Reglas del mundo', lista(b.reglas_mundo || [])))
  cont.append(bloque('Lugares', lista(b.lugares || [], (l) => [el('b', '', l.nombre + ': '), el('span', '', l.descripcion)])))
  const canal = b.canal || {}
  cont.append(bloque('El comunicador', el('p', '', canal.tipo), lista(canal.limitaciones || []),
    el('p', 'nota', t('Tu papel') + ': ' + b.papel_jugador)))
  cont.append(bloque('Finales posibles', el('p', '', (b.tipos_final || []).map(nombreFinal).join(' · '))))
  const notas = [...(b.notas_revision || []), ...(h.notas_director || [])]
  if (notas.length) cont.append(bloque('Notas del Director', lista(notas)))
}

$('#redactar').onsubmit = async (e) => {
  e.preventDefault()
  const caja = $('#texto')
  const texto = caja.value.trim()
  if (!texto || !partidaAbierta) return
  caja.value = ''
  ajustarCaja()
  contar()
  try {
    await api(`partidas/${partidaAbierta}/mensajes`, { method: 'POST', body: { texto } })
  } catch (err) {
    caja.value = texto
    contar()
    alert(t('No se pudo enviar') + ': ' + err.message)
  }
}

function contar() {
  // Con límite de caracteres del canal (SMS, buscapersonas…): contador; lo que pase se parte en trozos
  const limite = partida?.canal?.limite || 0
  const el = $('#contador')
  const n = $('#texto').value.length
  el.hidden = !limite || !n
  if (!limite) return
  el.textContent = n <= limite ? `${n}/${limite}` : `${n}/${limite} · ${Math.ceil(n / limite)}×`
  el.classList.toggle('pasado', n > limite)
  el.title = `${t('Los mensajes largos se parten en trozos de')} ${limite} ${t('caracteres')}`
}

function ajustarCaja() {
  // Alta como su texto (con los bordes: si no, a una línea ya salía la barra de desplazamiento), hasta 140 px;
  // la barra, solo pasado ese tope
  const c = $('#texto')
  c.style.height = 'auto'
  const bordes = c.offsetHeight - c.clientHeight
  const alto = c.scrollHeight + bordes
  c.style.height = Math.min(alto, 140) + 'px'
  c.classList.toggle('desborda', alto > 140)
}
$('#texto').addEventListener('input', () => { ajustarCaja(); contar() })
$('#texto').addEventListener('keydown', (e) => {
  // Intro envía en escritorio; Mayús+Intro, salto de línea. En el móvil, el botón.
  if (e.key === 'Enter' && !e.shiftKey && matchMedia('(pointer: fine)').matches) {
    e.preventDefault()
    $('#redactar').requestSubmit()
  }
})

// --- avisos (Web Push) -----------------------------------------------------------------------------------------

const enMarco = window.top !== window.self
const hayPush = 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window
let registro = null

function claveBytes(b64) {
  const s = atob(b64.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - b64.length % 4) % 4))
  return Uint8Array.from(s, (c) => c.charCodeAt(0))
}

// En la app de Android (Capacitor, app/): la misma página, pero los avisos van por FCM con el plugin nativo
// «Anyone» (MainActivity.java), que da el token; el VPS lo guarda en «dispositivos». La WebView no tiene Web Push.
const nativa = !!window.Capacitor?.isNativePlatform?.() && !COMPARTIDA
const nativo = (metodo, datos = {}) => window.Capacitor.nativePromise('Anyone', metodo, datos)

// Pinta la caja de avisos de Ajustes y dice cómo están: 'on', 'off' o null (aquí no se pueden activar)
async function avisosApp() {
  const texto = $('#avisos-texto')
  const boton = $('#avisos-boton')
  const probar = $('#avisos-probar')
  $('#avisos').hidden = false
  boton.hidden = false
  probar.hidden = true
  const e = await nativo('estado').catch(() => ({}))
  if (e.permiso === 'denied') {
    texto.textContent = t('Las notificaciones de Anyone están desactivadas en Android.')
    boton.textContent = t('Ajustes de Android')
    boton.onclick = () => nativo('abrirAjustes')
    return 'off'
  }
  if (e.activados && e.permiso === 'granted') {
    texto.textContent = t('Avisos activados en este móvil.')
    boton.textContent = t('Desactivar')
    boton.onclick = desactivarAvisos
    probar.hidden = false
    return 'on'
  }
  texto.textContent = t('Activa los avisos para enterarte cuando te escriba.')
  boton.textContent = t('Activar avisos')
  boton.onclick = activarAvisos
  return 'off'
}

// Pide (si hace falta) el permiso y el token, y lo manda al VPS. También al abrir la app: el token puede cambiar
// y así queda con la cuenta que haya entrado.
async function activarApp() {
  const { token } = await nativo('activar')
  await api('dispositivos', { method: 'POST', body: { token } })
  localStorage.setItem('anyone-fcm', token)
}

async function avisos() {
  if (nativa) return avisosApp()
  const caja = $('#avisos')
  const texto = $('#avisos-texto')
  const boton = $('#avisos-boton')
  const probar = $('#avisos-probar')
  probar.hidden = true
  if (enMarco) {
    // Dentro del hub (iframe) el navegador no deja pedir permiso: hay que abrirla aparte
    texto.textContent = t('Para recibir avisos, abre Anyone en su propia pestaña.')
    boton.textContent = t('Abrir')
    boton.onclick = () => window.open(location.href, '_blank')
    caja.hidden = false
    return null
  }
  if (!hayPush) {
    const ios = /iPhone|iPad/.test(navigator.userAgent)
    caja.hidden = !ios
    texto.textContent = t('En iPhone, los avisos solo funcionan con la página añadida a la pantalla de inicio.')
    boton.hidden = true
    return null
  }
  boton.hidden = false
  caja.hidden = false
  if (Notification.permission === 'denied') {
    texto.textContent = t('Los avisos están bloqueados para esta página: actívalos en los ajustes del navegador.')
    boton.hidden = true
    return 'off'
  }
  registro = registro || await navigator.serviceWorker.register('sw.js').catch(() => null)
  const sus = registro && await registro.pushManager.getSubscription()
  if (sus && Notification.permission === 'granted') {
    texto.textContent = t('Avisos activados en este dispositivo.')
    boton.textContent = t('Desactivar')
    boton.onclick = desactivarAvisos
    probar.hidden = false
    return 'on'
  }
  texto.textContent = t('Activa los avisos para enterarte cuando te escriba.')
  boton.textContent = t('Activar avisos')
  boton.onclick = activarAvisos
  return 'off'
}

// --- arriba de la lista: versión nueva de la app, o avisos apagados -----------------------------------------------

async function avisoLista() {
  const caja = $('#aviso-lista')
  const texto = $('#aviso-lista-texto')
  const boton = $('#aviso-lista-boton')
  if (version?.hay) {
    texto.textContent = `${t('Hay una versión nueva de la app')} (${version.version}).`
    boton.textContent = t('Actualizar')
    boton.onclick = () => { location.hash = '#/ajustes'; actualizarApp() }
    caja.hidden = false
    return
  }
  const estado = await avisos()
  if (vistaActual !== 'lista') return
  caja.hidden = estado !== 'off'
  texto.textContent = t('Activa los avisos para enterarte cuando te escriba.')
  boton.textContent = t('Activar avisos')
  // Pedir permiso necesita el toque: se hace desde este mismo botón
  boton.onclick = async () => { await activarAvisos(); avisoLista() }
}

// --- la app: versión y actualizaciones (Actualizador.java) ---------------------------------------------------------

let version = null          // {actual, version, hay, tamano} de la última consulta
let actualizando = null     // {estado, progreso, error} mientras se descarga e instala

async function buscarVersion() {
  if (!nativa) return
  try { version = await nativo('buscarActualizacion') } catch (err) { console.warn(err) }
  pintarApp()
}

function pintarApp() {
  if (!nativa) return
  const texto = $('#app-texto')
  const boton = $('#app-boton')
  const barra = $('#app-progreso')
  const actual = version?.actual ? `${t('Versión')} ${version.actual}.` : ''
  barra.hidden = true
  boton.hidden = false
  const a = actualizando
  if (a?.estado === 'descargando') {
    texto.textContent = `${t('Descargando la versión')} ${version?.version || ''}…`
    barra.hidden = false
    barra.value = a.progreso || 0
    boton.hidden = true
  } else if (a?.estado === 'instalando') {
    texto.textContent = t('Android te pedirá confirmar la instalación.')
    boton.hidden = true
  } else if (a?.estado === 'permiso') {
    texto.textContent = t('Permite que Anyone instale apps (la pantalla que se ha abierto) y vuelve a pulsar «Actualizar».')
    boton.textContent = t('Actualizar')
    boton.onclick = actualizarApp
  } else if (version?.hay) {
    texto.textContent = `${actual} ${t('Hay una versión nueva')}: ${version.version}.` +
      (a?.estado === 'error' ? ' ' + a.error : '')
    boton.textContent = t('Actualizar')
    boton.onclick = actualizarApp
  } else {
    texto.textContent = `${actual} ${version ? t('Es la última.') : ''}`.trim()
    boton.textContent = t('Buscar actualizaciones')
    boton.onclick = async () => { boton.disabled = true; await buscarVersion(); boton.disabled = false }
  }
}

async function actualizarApp() {
  if (!version?.hay) await buscarVersion()
  if (!version?.hay) return
  actualizando = { estado: 'descargando', progreso: 0 }
  pintarApp()
  try {
    const r = await nativo('actualizar', { tamano: version.tamano || 0 })
    if (!r.permiso) actualizando = { estado: 'permiso' }
  } catch (err) {
    actualizando = { estado: 'error', error: err.message }
  }
  pintarApp()
}

if (nativa) {
  window.Capacitor.addListener('Anyone', 'actualizacion', (d) => {
    // hecho: Android ya ha cambiado la app (normalmente cierra esta); cancelado: se dijo que no
    actualizando = d.estado === 'hecho' || d.estado === 'cancelado' ? null : d
    pintarApp()
  })
  $('#app-android').onclick = () => nativo('abrirAjustes')
  // Al volver de dar el permiso de instalar apps, o tras un rato fuera: mirar otra vez
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) return
    if (actualizando?.estado === 'permiso') actualizarApp()
    else if (!actualizando) buscarVersion()
  })
}

async function activarAvisos() {
  if (nativa) {
    try { await activarApp() } catch (err) { if (!/denegado/.test(err.message)) alert(t('Error') + ': ' + err.message) }
    return avisos()
  }
  try {
    if (await Notification.requestPermission() !== 'granted') return avisos()
    registro = registro || await navigator.serviceWorker.register('sw.js')
    await navigator.serviceWorker.ready
    const { clave } = await api('push')
    const sus = await registro.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: claveBytes(clave) })
    await api('push', { method: 'POST', body: sus.toJSON() })
  } catch (err) {
    alert(t('Error') + ': ' + err.message)
  }
  avisos()
}

async function desactivarAvisos() {
  if (nativa) {
    const token = localStorage.getItem('anyone-fcm')
    if (token) await api('dispositivos/baja', { method: 'POST', body: { token } }).catch(() => {})
    localStorage.removeItem('anyone-fcm')
    await nativo('desactivar').catch(() => {})
    return avisos()
  }
  const sus = registro && await registro.pushManager.getSubscription()
  if (sus) {
    await api('push/baja', { method: 'POST', body: { endpoint: sus.endpoint } }).catch(() => {})
    await sus.unsubscribe()
  }
  avisos()
}

$('#avisos-probar').onclick = async () => {
  const { enviados } = await api('push/probar', { method: 'POST' })
  alert(t(enviados ? 'Enviado. Debería llegar en unos segundos.' : 'No hay ningún dispositivo con avisos.'))
}

if (hayPush && !enMarco && !COMPARTIDA && !nativa) {
  navigator.serviceWorker.register('sw.js').then((r) => { registro = r }).catch(() => {})
  // Si el aviso se pulsa con la página ya abierta y el navegador no deja navegar desde el service worker
  navigator.serviceWorker.addEventListener('message', (e) => { if (e.data?.ir) location.href = e.data.ir })
  // Si el navegador renovó la suscripción, se vuelve a mandar (el servidor la actualiza por endpoint)
  navigator.serviceWorker.ready.then(async (r) => {
    const sus = await r.pushManager.getSubscription()
    if (sus && Notification.permission === 'granted') api('push', { method: 'POST', body: sus.toJSON() }).catch(() => {})
  })
}

// --- cuentas ------------------------------------------------------------------------------------------------------

async function cargarYo() {
  try { yo = await api('yo') } catch { yo = null; return }
  // El idioma de los avisos lo decide el servidor con el de la interfaz: que coincida con el de esta página
  if (yo.idioma_ui !== idioma) api('yo/idioma', { method: 'POST', body: { idioma_ui: idioma } }).catch(() => {})
  $('#cuenta').classList.toggle('pendiente', !yo.tiene_clave)
  // En la app, con los avisos ya activados: el token de ahora, con esta cuenta
  if (nativa) nativo('estado').then((e) => { if (e.activados && e.permiso === 'granted') return activarApp() }).catch(() => {})
  if (nativa && !version) buscarVersion().then(() => { if (vistaActual === 'lista') avisoLista() })
  if (vistaActual === 'lista') $('#cuenta').hidden = false
}

function mostrarError(id, err) {
  const e = $(id)
  e.textContent = err ? err.message || String(err) : ''
  e.hidden = !err
}

function vistaEntrar() {
  mostrar('entrar')
  partidaAbierta = null
  mostrarError('#error-entrar', null)
  $('#form-entrar').nombre.focus()
}

$('#form-entrar').onsubmit = async (e) => {
  e.preventDefault()
  const f = e.target
  const boton = f.querySelector('[type=submit]')
  boton.disabled = true
  try {
    await api('entrar', { method: 'POST', body: { nombre: f.nombre.value.trim(), clave: f.clave.value } })
    f.reset()
    await cargarYo()
    location.hash = sessionStorage.getItem('anyone-volver') || '#/'
    sessionStorage.removeItem('anyone-volver')
  } catch (err) {
    mostrarError('#error-entrar', err)
  } finally {
    boton.disabled = false
  }
}

let codigoInvitacion = ''
async function vistaRegistro(codigo) {
  mostrar('registro')
  partidaAbierta = null
  codigoInvitacion = codigo
  mostrarError('#error-registro', null)
  $('#form-registro').hidden = true
  $('#registro-mal').hidden = true
  $('#registro-de').textContent = ''
  try {
    const inv = await api('invitacion/' + encodeURIComponent(codigo))
    $('#registro-de').textContent = inv.de ? `${t('Te invita')} ${inv.de}.` : ''
    $('#form-registro').hidden = false
  } catch {
    $('#registro-mal').hidden = false
  }
}

$('#form-registro').onsubmit = async (e) => {
  e.preventDefault()
  const f = e.target
  const boton = f.querySelector('[type=submit]')
  boton.disabled = true
  try {
    await api('registro', { method: 'POST', body: {
      codigo: codigoInvitacion, nombre: f.nombre.value.trim(), clave: f.clave.value, idioma_ui: idioma,
    } })
    f.reset()
    await cargarYo()
    location.hash = '#/'
  } catch (err) {
    mostrarError('#error-registro', err)
  } finally {
    boton.disabled = false
  }
}

const enlaceInvitacion = (codigo) => new URL('#/invitacion/' + codigo, location.href.split('#')[0]).href

function fila(...hijos) {
  const d = el('div', 'fila')
  d.append(...hijos)
  return d
}

async function vistaCuenta() {
  mostrar('cuenta')
  partidaAbierta = null
  await cargarYo()
  if (!yo) return
  $('#cuenta-nombre').textContent = yo.nombre
  document.querySelectorAll('#ajuste-idioma [data-idioma]').forEach((b) => {
    b.classList.toggle('activo', b.dataset.idioma === idioma)
  })
  avisos()
  $('#ajustes-app').hidden = !nativa
  if (nativa) { pintarApp(); if (!actualizando) buscarVersion() }
  $('#cuenta-sin-clave').hidden = yo.tiene_clave
  $('#abrir-clave').classList.toggle('primario', !yo.tiene_clave)
  $('#cuenta-limite').hidden = !yo.limite
  $('#cuenta-limite').textContent = yo.limite ? `${t('Puedes tener')} ${yo.limite} ${t('partidas en marcha a la vez.')}` : ''
  $('#admin').hidden = !yo.admin
  if (yo.admin) pintarAdmin()
}

async function pintarAdmin() {
  let d
  try { d = await api('invitaciones') } catch { return }
  const inv = $('#invitaciones')
  inv.replaceChildren()
  for (const i of d.invitaciones) {
    const copiar = el('button', 'boton pequeño', t('Copiar'))
    copiar.onclick = async () => {
      try { await navigator.clipboard.writeText(enlaceInvitacion(i.codigo)) } catch { prompt('', enlaceInvitacion(i.codigo)) }
      copiar.textContent = t('Copiado')
    }
    const quitar = el('button', 'boton pequeño peligro', t('Quitar'))
    quitar.onclick = async () => { await api('invitaciones/' + i.codigo, { method: 'DELETE' }).catch(() => {}); pintarAdmin() }
    inv.append(fila(el('span', 'crece', enlaceInvitacion(i.codigo)),
      el('small', 'nota', `${t('caduca')} ${hora(i.caduca)}`), copiar, quitar))
  }
  const us = $('#usuarios')
  us.replaceChildren()
  for (const u of d.usuarios) {
    const f = fila(el('span', 'crece', u.nombre + (u.admin ? ` · ${t('administrador')}` : '')),
      el('small', 'nota', `${u.partidas} ${t('partidas')} · ${u.activas} ${t('en marcha')}` +
        (u.bloqueado ? ` · ${t('sin acceso')}` : '')))
    f.classList.toggle('sin-acceso', u.bloqueado)
    if (!u.admin) {
      const editar = el('button', 'boton pequeño', t('Editar'))
      editar.onclick = () => abrirUsuario(u)
      f.append(editar)
    }
    us.append(f)
  }
}

// El administrador con otra persona: nombre, contraseña nueva, quitar/devolver el acceso, borrarla
let usuarioAbierto = null
function abrirUsuario(u) {
  usuarioAbierto = u
  $('#usuario-titulo').textContent = u.nombre
  $('#usuario-datos').textContent = `${t('cuenta creada')} ${hora(u.creado)} · ${u.partidas} ${t('partidas')} · ` +
    `${u.activas} ${t('en marcha')}` + (u.bloqueado ? ` · ${t('sin acceso')}` : '')
  $('#form-usuario-nombre').nombre.value = u.nombre
  $('#form-usuario-clave').reset()
  $('#usuario-acceso').textContent = t(u.bloqueado ? 'Devolver el acceso' : 'Quitar el acceso')
  $('#usuario-acceso').classList.toggle('peligro', !u.bloqueado)
  mostrarError('#error-usuario', null)
  abrirHoja('#hoja-usuario')
}

async function accionUsuario(ruta, opciones, cerrar = false) {
  try {
    await api(`usuarios/${usuarioAbierto.id}${ruta}`, opciones)
    mostrarError('#error-usuario', null)
    if (cerrar) cerrarHoja('#hoja-usuario')
    await pintarAdmin()
    return true
  } catch (err) {
    mostrarError('#error-usuario', err)
    return false
  }
}

$('#form-usuario-nombre').onsubmit = async (e) => {
  e.preventDefault()
  const nombre = e.target.nombre.value.trim()
  if (await accionUsuario('/nombre', { method: 'POST', body: { nombre } })) {
    usuarioAbierto.nombre = nombre
    $('#usuario-titulo').textContent = nombre
  }
}
$('#form-usuario-clave').onsubmit = async (e) => {
  e.preventDefault()
  if (await accionUsuario('/clave', { method: 'POST', body: { nueva: e.target.nueva.value } })) {
    e.target.reset()
    alert(t('Guardada.'))
  }
}
$('#usuario-acceso').onclick = async () => {
  const quitar = !usuarioAbierto.bloqueado
  if (quitar && !confirm(t('¿Quitarle el acceso? Se cierran sus sesiones y sus partidas en marcha se pausan hasta que se lo devuelvas.'))) return
  if (await accionUsuario('/acceso', { method: 'POST', body: { acceso: !quitar } })) {
    abrirUsuario({ ...usuarioAbierto, bloqueado: quitar })
  }
}
$('#usuario-borrar').onclick = async () => {
  if (!confirm(t('¿Borrar la cuenta y todas sus partidas? No se puede deshacer.'))) return
  await accionUsuario('', { method: 'DELETE' }, true)
}

$('#invitar').onclick = async () => {
  try {
    const { codigo } = await api('invitaciones', { method: 'POST' })
    try { await navigator.clipboard.writeText(enlaceInvitacion(codigo)) } catch { /* se copia desde la lista */ }
  } catch (err) {
    alert(t('Error') + ': ' + err.message)
  }
  pintarAdmin()
}

// Cambiar el usuario y la contraseña: cada uno en su hoja
$('#abrir-nombre').onclick = () => {
  $('#form-nombre').nombre.value = yo?.nombre || ''
  mostrarError('#error-nombre', null)
  abrirHoja('#hoja-nombre')
  $('#form-nombre').nombre.focus()
}
$('#abrir-clave').onclick = () => {
  $('#form-clave').reset()
  $('#campo-actual').hidden = !yo?.tiene_clave
  mostrarError('#error-clave', null)
  abrirHoja('#hoja-clave')
  const f = $('#form-clave')
  ;(yo?.tiene_clave ? f.actual : f.nueva).focus()
}

$('#form-nombre').onsubmit = async (e) => {
  e.preventDefault()
  const f = e.target
  try {
    await api('yo/nombre', { method: 'POST', body: { nombre: f.nombre.value.trim() } })
    cerrarHoja('#hoja-nombre')
    vistaCuenta()
  } catch (err) {
    mostrarError('#error-nombre', err)
  }
}

$('#form-clave').onsubmit = async (e) => {
  e.preventDefault()
  const f = e.target
  try {
    await api('yo/clave', { method: 'POST', body: { actual: f.actual.value, nueva: f.nueva.value } })
    f.reset()
    cerrarHoja('#hoja-clave')
    alert(t('Guardada.'))
    vistaCuenta()
  } catch (err) {
    mostrarError('#error-clave', err)
  }
}

// Las hojas se cierran con su botón «Cancelar/Cerrar» o tocando fuera
for (const id of ['#hoja-nombre', '#hoja-clave', '#hoja-usuario']) {
  const h = $(id)
  h.onclick = (e) => { if (e.target === h || e.target.closest('[data-cerrar]')) cerrarHoja(id) }
}

$('#salir').onclick = async () => {
  // Los avisos de este dispositivo eran de esta cuenta: fuera también
  await desactivarAvisos().catch(() => {})
  await api('salir', { method: 'POST' }).catch(() => {})
  yo = null
  sessionStorage.removeItem('anyone-volver')
  location.hash = '#/entrar'
}
$('#cuenta').onclick = () => { location.hash = '#/ajustes' }

// --- menú y navegación -------------------------------------------------------------------------------------------

// Hojas (el menú ⋯, compartir, cambiar usuario o contraseña, una persona): abrir una apunta una entrada en el
// historial, así el botón Atrás (del móvil o del navegador) cierra la hoja en vez de cambiar de página.
function abrirHoja(id) {
  const h = $(id)
  if (!h.hidden) return
  h.hidden = false
  history.pushState({ hoja: id }, '')
}
function cerrarHoja(id) {
  const h = $(id)
  if (h.hidden) return
  h.hidden = true
  if (history.state?.hoja === id) history.back()  // quita su entrada (el popstate ya no encuentra nada abierto)
}
// De una hoja a otra (⋯ → Compartir) sin tocar el historial: Atrás cierra la segunda
function cambiarHoja(de, a) {
  $(de).hidden = true
  $(a).hidden = false
  history.replaceState({ hoja: a }, '')
}
// A otra página desde una hoja: su entrada se sustituye (Atrás vuelve a donde estaba, sin la hoja)
function irDesdeHoja(id, hash) {
  $(id).hidden = true
  if (history.state?.hoja === id) location.replace(hash)
  else location.hash = hash
}
addEventListener('popstate', () => {
  document.querySelectorAll('.hoja').forEach((h) => { if (!h.hidden && history.state?.hoja !== '#' + h.id) h.hidden = true })
})

$('#menu').onclick = () => abrirHoja('#hoja')
$('#cerrar-hoja').onclick = () => cerrarHoja('#hoja')
$('#hoja').onclick = (e) => { if (e.target.id === 'hoja') cerrarHoja('#hoja') }
$('#abandonar').onclick = async () => {
  cerrarHoja('#hoja')
  if (!partidaAbierta || !confirm(t('¿Abandonar esta partida? No se puede deshacer.'))) return
  await api(`partidas/${partidaAbierta}/terminar`, { method: 'POST' })
}
$('#borrar').onclick = async () => {
  cerrarHoja('#hoja')
  if (!partidaAbierta || !confirm(t('¿Borrar esta partida? Desaparece del todo (también su enlace compartido). No se puede deshacer.'))) return
  const id = partidaAbierta
  cerrarCanal()
  try {
    await api(`partidas/${id}`, { method: 'DELETE' })
    location.hash = '#/'
  } catch (err) {
    alert(t('Error') + ': ' + err.message)
    abrirCanal(id)
  }
}

// Compartir: un enlace de solo lectura (…/c/<clave>) que no pide entrar con la cuenta
const enlaceDe = (clave) => new URL('c/' + clave, location.href.split('#')[0]).href
$('#compartir').onclick = async () => {
  if (!partidaAbierta) return cerrarHoja('#hoja')
  try {
    const { clave } = await api(`partidas/${partidaAbierta}/compartir`, { method: 'POST' })
    if (partida) partida.compartir = clave
    $('#compartir').textContent = t('Enlace para compartir')
    $('#enlace-compartir').value = enlaceDe(clave)
    $('#copiar-enlace').textContent = t('Copiar el enlace')
    cambiarHoja('#hoja', '#hoja-compartir')
    $('#enlace-compartir').select()
  } catch (err) {
    cerrarHoja('#hoja')
    alert(t('Error') + ': ' + err.message)
  }
}
$('#copiar-enlace').onclick = async () => {
  const campo = $('#enlace-compartir')
  try { await navigator.clipboard.writeText(campo.value) } catch { campo.select(); document.execCommand('copy') }
  $('#copiar-enlace').textContent = t('Copiado')
}
$('#dejar-compartir').onclick = async () => {
  if (!partidaAbierta || !confirm(t('¿Dejar de compartir? El enlace dejará de funcionar.'))) return
  try {
    await api(`partidas/${partidaAbierta}/compartir`, { method: 'DELETE' })
    if (partida) partida.compartir = null
    $('#compartir').textContent = t('Compartir')
    cerrarHoja('#hoja-compartir')
  } catch (err) {
    alert(t('Error') + ': ' + err.message)
  }
}
$('#cerrar-compartir').onclick = () => cerrarHoja('#hoja-compartir')
$('#hoja-compartir').onclick = (e) => { if (e.target.id === 'hoja-compartir') cerrarHoja('#hoja-compartir') }

$('#atras').onclick = () => {
  location.hash = vistaActual === 'historia' ? '#/p/' + $('#vista-historia').dataset.id : '#/'
}
$('#nueva').onclick = () => { location.hash = '#/nueva' }
function cambiarIdioma(nuevo) {
  idioma = nuevo
  localStorage.setItem('anyone-idioma', idioma)
  if (!COMPARTIDA) api('yo/idioma', { method: 'POST', body: { idioma_ui: idioma } }).catch(() => {})
  aplicarTextos()
  if (!COMPARTIDA) pc()
  ruta()
}
$('#idioma').onclick = () => cambiarIdioma(idioma === 'es' ? 'en' : 'es')
document.querySelectorAll('#ajuste-idioma [data-idioma]').forEach((b) => {
  b.onclick = () => { if (b.dataset.idioma !== idioma) cambiarIdioma(b.dataset.idioma) }
})

function ruta() {
  const h = location.hash
  if (COMPARTIDA) {
    // Una sola partida: el chat o su historia (el número da igual: la clave dice cuál es)
    return /\/historia$/.test(h) ? vistaHistoria(0) : vistaChat(0)
  }
  const m = h.match(/^#\/p\/(\d+)$/)
  if (m) return vistaChat(+m[1])
  const mh = h.match(/^#\/p\/(\d+)\/historia$/)
  if (mh) return vistaHistoria(+mh[1])
  partidaAbierta = null
  if (h === '#/entrar') return vistaEntrar()
  const mi = h.match(/^#\/invitacion\/([\w-]+)$/)
  if (mi) return vistaRegistro(mi[1])
  if (h === '#/ajustes' || h === '#/cuenta') return vistaCuenta()
  if (h === '#/nueva') return vistaNueva()
  vistaLista()
}
addEventListener('hashchange', ruta)

aplicarTextos()
// Proyecto aparcado: el mensaje sale cada vez que se entra (no en los enlaces compartidos, que son solo para leer)
$('#parado').hidden = !!COMPARTIDA
$('#parado-cerrar').onclick = () => { $('#parado').hidden = true }
// El idioma se cambia en Ajustes; en un enlace compartido (sin cuenta ni Ajustes), con el botón de la cabecera
$('#idioma').hidden = !COMPARTIDA
if (!COMPARTIDA) {
  if (!/^#\/(entrar|invitacion\/)/.test(location.hash)) cargarYo()
  pc()
  setInterval(() => { if (partidaAbierta === null && yo) pc() }, 15000)
}
ruta()
