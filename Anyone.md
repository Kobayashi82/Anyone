# Anyone — Juego narrativo en tiempo real con IA local

> Nombre provisional: **Anyone** (en código `anyone`, paquete `net.kobayashi82.anyone`). La interrogación solo en el logo ("Anyone?"), nunca en el nombre técnico.

## Idea

Un personaje te escribe por mensajes y tú le contestas, ayudándole a salir adelante. **No hay historia escrita**: la IA local inventa cada partida desde cero (personaje, situación, mundo, secretos) y la historia **evoluciona dinámicamente** según lo que pasa y lo que decidís entre los dos. Ninguna partida es igual. El jugador puede escribir texto libre, no solo elegir opciones.

Todo pasa **en tiempo real**: puede haber un diálogo fluido y, en un momento dado, el personaje dice "voy a por leña para el fuego de esta noche" y no vuelve a escribir hasta una hora después. Los mensajes llegan como notificación push.

La única inspiración es el formato de mensajes en tiempo real de juegos como *Lifeline*; ni la historia ni los personajes tienen nada que ver.

## Requisitos clave

- **Multiusuario**: varias personas, cada una con una o varias partidas independientes.
- El personaje escribe por iniciativa propia a horas que decide la IA (el jugador no sabe cuándo).
- El jugador puede escribir en cualquier momento, aunque el personaje no esté disponible.
- **El PC con la IA puede estar apagado o con la GPU ocupada.** El juego sigue funcionando igual.
- Historias coherentes, con objetivo, peligro real (heridas, muerte) y un final que llega a su debido tiempo: ni en dos días ni nunca.
- Nada scriptado de antemano: ni siquiera el Director sabe al empezar cómo va a acabar.

## Arquitectura

```
┌──────────────┐   FCM push    ┌──────────────────────────────┐   WireGuard   ┌──────────────────────┐
│  App Android │ ◄──────────── │ VPS — "Orquestador"          │ ────────────► │ PC — "Worker IA"     │
│ (varios      │ ── HTTPS ───► │ Python, SQLite, scheduler,   │ ◄──────────── │ Bonsai 2.5 + ComfyUI │
│  usuarios)   │               │ usuarios, cola               │               │ + aviso en pantalla  │
└──────────────┘               └──────────────────────────────┘               └──────────────────────┘
```

Dos scripts: uno en el VPS y otro en el PC. El VPS es el que llama al PC (el PC está en la red WireGuard).

### VPS — Orquestador (Python)

- Siempre encendido. Guarda **todo**: usuarios, partidas, mensajes, biblias, estado del mundo, cola de eventos.
- **Usuarios**: registro/login con token propio para la app (Authelia delante no sirve para la app: ruta excluida en Caddy o auth propia). Límite de partidas activas por usuario.
- **Scheduler**: eventos con fecha (`wake_at`). Cuando vence uno, intenta generar en el PC.
- **Cola global con reparto justo**: la GPU es compartida; turnos entre usuarios (round robin) además de prioridades (ver más abajo).
- Llama al PC por WireGuard. Si no responde en X segundos, está ocupado o el usuario cancela la generación, aplica el fallback.
- **Tira los dados** (resolución de riesgos) y valida/aplica los cambios de estado que propone la IA.
- Envía notificaciones por **FCM** (igual que el cliente de correo).
- VPS pequeño (1 vCore, 2 GB): SQLite + FastAPI (o similar) + scheduler sencillo va sobrado.

### PC — Worker IA (Python)

- Servicio HTTP accesible solo por la IP de WireGuard.
- Llama al LLM local (endpoint compatible OpenAI) y, ocasionalmente, a ComfyUI.
- Cola interna de una en una (una sola GPU).
- **Sin herramientas ni MCPs para la IA.** El modelo solo devuelve JSON; el código decide qué hacer con él.

#### Antes de generar: comprobar si se puede usar el PC

1. **¿Estoy jugando o la GPU está ocupada?**
   - `nvidia-smi`: uso de GPU, VRAM y procesos.
   - Windows: `SHQueryUserNotificationState` indica si hay una app D3D a pantalla completa (`QUNS_RUNNING_D3D_FULL_SCREEN`), modo presentación, etc.
   - Si está ocupado → no se muestra nada; se responde "ocupado" al VPS y este pospone o usa el respaldo.
2. **Si está libre → aviso con cuenta atrás de 10 s.**
   - Ventanita pequeña propia (Python: Qt/PySide o tkinter) en una esquina, **siempre encima pero sin robar el foco** (`WS_EX_NOACTIVATE`/`WS_EX_TOPMOST`), semitransparente.
   - Texto tipo "Generando respuesta para [partida] en 10 s", barra de progreso y botones **Cancelar** / **Posponer**.
   - Si no se cancela → genera. Si se cancela → avisa al VPS, que reprograma o usa el respaldo.
   - Visible pero no intrusivo: sin sonido, sin foco, desaparece al terminar.

### App Android

- Login; lista de partidas (activa/terminada, último mensaje, estado: "en el comunicador", "sin señal", "escribiendo…").
- Vista chat por partida, con imágenes ocasionales.
- Botones de opciones rápidas (si la IA las propone) + texto libre.
- **Nueva partida** con brief (ver "Inicio de partida").
- Al terminar: ver la **biblia del Director** (qué estaba pasando de verdad) y opción de **continuar** con una nueva historia que parte de ese final.
- Push por FCM que abre la partida correspondiente.

## El modelo

- **Bonsai 2.5 27B (PrismML)**, versión ternaria (pqt1). Basado en Qwen3.8 27B, ~5,9 GB, con **visión**, **razonamiento**, JSON y contexto de hasta 256K.
- La visión permite analizar las imágenes generadas; el contexto largo permite meter bastante historial.
- **VRAM (12 GB, RTX 4070 Super)**: Bonsai y FLUX.2 Klein (ComfyUI) no caben a la vez → para generar una imagen hay que descargar el LLM, generar, y volver a cargarlo.
- **Censura**: el modelo no es abliterated y su filtro puede ser demasiado estricto. No hay (por ahora) un Bonsai 2.5 abliterated conocido; sí de versiones anteriores, pero en FP16 (se pierde la ventaja de tamaño) o de procedencia dudosa. Plan:
  1. Primero, buen system prompt: dejar claro que es ficción y que el Director es el autor de una novela. Heridas, muerte y violencia de supervivencia suelen pasar sin problema así.
  2. Anotar en qué tipo de escenas salta el filtro y ajustar.
  3. Ojo: los modelos abliterated tienden a ser **más complacientes**, y aquí interesa que el personaje discuta y se niegue a hacer locuras.

## Los dos papeles: Director y Personaje

**Es el mismo modelo (Bonsai) con dos prompts distintos y en llamadas separadas.** No comparten memoria: toda la información que se pasan va a través del código del VPS.

| | Director | Personaje |
|---|---|---|
| Qué es | El autor de la novela | El protagonista |
| Qué ve | Biblia completa (secretos, finales), estado completo, hechos, hilos | Solo lo que el personaje sabe, estado visible, resumen y conversación |
| Qué devuelve | Decisiones para el sistema (eventos, objetivo del tramo, pistas, final) | Mensajes al jugador, acciones, cuándo vuelve |
| Cuándo se le llama | Al crear la partida, cada cierto tiempo y en momentos clave | Cada vez que hay que escribir al jugador |
| Razonamiento | **Activado** (planificar le viene bien) | **Desactivado** (más rápido y natural) |
| Escribe al jugador | Nunca | Sí, es el único |

El Director no necesita contexto continuo: en cada llamada recibe biblia + estado + hechos + hilos + resumen + últimos mensajes, decide y termina.

## Narrativa dinámica

### Qué es fijo desde el principio (lo mínimo)

- Premisa y **reglas del mundo** (incluido el nivel de realismo: qué existe y qué no).
- **Objetivo final** (p. ej. ser rescatado), sin decir cómo.
- Uno o dos **secretos de fondo**, vagos ("en la isla hubo alguien antes").
- **Tipos de final** posibles (rescate, muerte, final abierto…), sin el camino para llegar.
- El **canal de comunicación** y sus limitaciones.

### Qué se decide sobre la marcha

- **Objetivo del tramo actual**: en cada revisión, el Director fija solo el siguiente objetivo cercano según lo que ha pasado ("ahora lo urgente es el agua"). Si el jugador propone hacer una balsa, el tramo pasa a ser la balsa. No hay lista de capítulos predefinida.
- **Hilos abiertos**: lista que crece con lo que va surgiendo ("humo en la otra isla", "el tobillo no mejora", "el avión del martes"). El Director decide cuáles retomar y cuáles cerrar.
- **Semillas**: pistas que el Director planta para que den fruto más adelante. **Un giro solo vale si se sembró antes.** Así nada parece sacado de la manga.
- **Los secretos se concretan tarde**: "hubo alguien antes" puede acabar siendo un pescador, un campamento militar… según lo que encaje con lo vivido.

### Qué mantiene la coherencia y el interés

Los modelos fallan de tres formas típicas: inventan soluciones mágicas, olvidan lo que pasó y son demasiado amables. Contramedidas:

- **Reglas del mundo**: el Director tiene prohibido el *deus ex machina*.
- **Hechos establecidos**: lista que guarda el código ("la cueva está al este", "quedan 3 cerillas") y que siempre va en el contexto.
- **Estado del mundo en el código**: la IA propone cambios, el código los valida y aplica.
- **Los dados los tira el código**: la IA declara la acción y su riesgo ("cruzar el arrecife de noche, riesgo alto"); el código tira y le comunica el resultado. Sin esto, casi todo saldría bien.
- **Control de tensión**: si lleva mucho tiempo tranquilo, el Director está obligado a introducir un problema; si lleva mucho sufriendo, le da un respiro.

### Reloj narrativo y finales

- **Antes de la duración mínima** (p. ej. 5 días): no se permite ningún final, salvo muerte por decisiones claramente malas.
- **Entre el mínimo y el máximo**: el final llega cuando se cumplen sus condiciones (rescate si hay señal visible y un barco en la ruta; muerte si la salud llega a 0…).
- **Pasado el máximo**: el Director está obligado a llevar la historia hacia un final.
- Duración mínima/máxima configurables en el brief.
- Tras el final: opción de **continuar** (nueva biblia que parte de ese final).

### Heridas y muerte

- Las heridas se guardan en el estado **con efectos concretos**: tobillo torcido → tarda el doble; herida sin limpiar → riesgo de infección.
- **La muerte avisa antes**: fiebre, debilidad, agua que se acaba… nunca de golpe y sin señales.
- Opción en el brief: "puede morir: sí/no".

## Ritmo y comunicación

### Dos estados del personaje

- **En el comunicador**: conversación fluida, respuestas en segundos o minutos.
- **Ausente**: no puede contestar. Los mensajes del jugador se acumulan y los lee al volver.

La IA decide cuándo se va ("voy a por leña") y cuándo vuelve (`siguiente_despertar`).

### El comunicador como mecánica

La historia tiene que explicar **cómo os comunicáis**, y eso se convierte en mecánica de juego:

- Puede ser un equipo fijo en la base (radio, terminal…): si el personaje no está en la base, no puede hablar. El código lo hace cumplir.
- Limitaciones: batería, alcance, ventanas de satélite (solo se puede hablar a ciertas horas), interferencias (mensajes cortados).
- Fabricar algo portátil o mejorar el equipo es una forma de avanzar en la historia.
- **El papel del jugador** también se define en la biblia: ¿quién eres para el personaje? ¿Un operador, un radioaficionado que captó la señal por casualidad…?

## Imágenes (ocasionales)

- **Justificación dentro de la historia**: el personaje tiene una cámara y manda una foto, encuentra un dibujo, escanea algo… Una cámara mala (grano, baja resolución) además disimula los fallos de la IA.
- **Límite en el código**: como mucho una cada X días o en momentos clave, no cuando la IA quiera.
- **Flujo**: la IA propone `imagen: {prompt, motivo}` → el código decide si se permite → descarga el LLM → ComfyUI (FLUX.2 Klein) genera → recarga el LLM → **pasada de visión**: Bonsai describe la imagen real → **esa descripción pasa a ser lo que ocurre en la historia** (se añade a hechos establecidos) → se envía al jugador junto al mensaje.
- **Coherencia visual**: descripciones visuales fijas del personaje y los lugares en la biblia; FLUX.2 Klein admite imágenes de referencia para que se parezcan entre fotos.
- Es una idea a validar; si no funciona bien, se quita sin afectar al resto.

## Retos: el jugador aporta

El personaje puede pedir ayuda concreta: una operación ("tengo 3,5 litros y somos dos, ¿cuántos días aguantamos con medio litro por cabeza?"), un conocimiento ("¿cómo potabilizo agua sin hervirla?"), interpretar algo ("te leo lo que pone en la placa del motor…") o tomar una decisión urgente. **El tiempo y el resultado importan**: responder tarde o mal tiene consecuencias.

### Quién hace qué

- **La IA (Personaje/Director)** propone el reto: la pregunta, cómo se evalúa, el plazo dentro de la historia y qué pasa en cada caso.
- **Python** lleva el reloj y evalúa:
  - **Plazo**: el VPS guarda `vence_at` y programa un evento. Si vence sin respuesta, se aplica la consecuencia "tarde". Nada de tiempos depende de la IA.
  - **Cálculos**: la IA da la **expresión o los datos** (`3.5 / (0.5 * 2)`), nunca el resultado. Python calcula la solución y compara con la respuesta del jugador, con tolerancia.
  - **Respuestas abiertas** (conocimiento, consejos): las evalúa el Director con una rúbrica que se definió al crear el reto (correcto / parcial / incorrecto / peligroso). Que el jugador busque en internet es parte del juego.
- **Consecuencias** según el resultado: correcto a tiempo, parcial, incorrecto, tarde. Cada una con su `mensaje_respaldo` ya escrito, por si el PC está apagado cuando toque.

### Reglas para que sea justo

- **Pocos retos y con sentido**: el código limita la frecuencia (p. ej. uno cada X horas de juego).
- **Plazos acordes a la historia**: "antes de que anochezca" → horas; "el agua sube, ¡rápido!" → minutos, y solo si el personaje está en el comunicador.
- **Sin retos con plazo durante las horas de silencio nocturno.**
- **El plazo empieza cuando llega la notificación al móvil**, como en la vida real: el personaje no sabe si lo has leído. La hora de llegada se ve en la notificación.
  - Se usa la hora de **entrega confirmada** (la app avisa al VPS al recibir el push), no la de envío: Android puede retrasar notificaciones (Doze, móvil apagado, sin cobertura).
  - Si no hay confirmación de entrega en un margen razonable, el plazo cuenta desde el envío pero se alarga.
- **Fallar no es game over**: complica la historia (se pierde agua, una herida, un hilo nuevo), salvo que se acumulen errores graves.
- El personaje puede **dudar del jugador** si la respuesta le parece mal ("¿seguro? eso no me cuadra"): así una respuesta errónea no se aplica a ciegas y el jugador puede corregir.

### Estructura del reto

Dentro de la respuesta del Personaje (o propuesto por el Director):

```json
"reto": {
  "tipo": "calculo",
  "pregunta_en_historia": "tengo 3,5 litros, somos dos y bebemos medio litro cada uno al día. ¿para cuántos días?",
  "calculo": { "expresion": "3.5 / (0.5 * 2)", "tolerancia": 0.1, "unidad": "días" },
  "rubrica": null,
  "plazo": { "minutos": 30 },
  "consecuencias": {
    "correcto": { "efecto": "raciona bien el agua", "cambios_estado": {}, "mensaje_respaldo": "3 días y medio. vale, lo apunto." },
    "incorrecto": { "efecto": "raciona mal y se queda sin agua antes", "cambios_estado": { "recursos.agua_litros": -0.5 }, "mensaje_respaldo": "..." },
    "tarde": { "efecto": "lo calcula ella, con prisa y mal", "cambios_estado": {}, "mensaje_respaldo": "no contestabas. he hecho la cuenta yo, espero que esté bien" }
  }
}
```

Para tipo `conocimiento`, `calculo` es `null` y `rubrica` describe qué es correcto, parcial, incorrecto y peligroso.

## Inicio de partida

### Brief del jugador (opcional)

- Texto libre: qué le apetece ("algo en el mar", "con algo de misterio").
- Ajustes: tono (más humor / más drama), si puede morir, duración mínima/máxima, mensajes al día, horas de silencio nocturno.
- O **"sorpréndeme"** sin nada.

El Director trata el brief como restricciones.

### Generación de la historia

El problema no suele ser la calidad sino que **todas las historias se parezcan**. Por eso:

1. **El azar lo pone el código.** Tablas de elementos de las que se saca una combinación al azar:
   - Lugar: isla, desierto, base polar, barco a la deriva, cueva tras un derrumbe, estación orbital…
   - Causa: accidente, tormenta, error humano, sabotaje…
   - Personaje: oficio, edad, un rasgo y un defecto ("bióloga marina, 50 años, testaruda, miedo a la oscuridad").
   - Complicación inicial: herido, sin agua, con alguien más, sin luz…
   - Canal de comunicación.
   Se combina con el brief. La IA **desarrolla** la combinación en vez de inventarlo todo.
2. **Por pasos**: premisa (3-4 líneas) → mundo y reglas → personaje y su voz → canal de comunicación y papel del jugador → situación inicial → primer mensaje.
3. **Autorrevisión del Director** con una lista: ¿objetivo claro?, ¿imposible de resolver en dos días?, ¿el comunicador tiene limitaciones?, ¿creíble según las reglas? Si falla, se corrige.
4. **Opcional: el jugador elige** entre 3 sinopsis cortas sin spoilers.
5. **Empezar en mitad de la acción**: el primer mensaje no es una presentación ("hola, me llamo…") sino algo como "¿hay alguien? ¿HAY ALGUIEN ESCUCHANDO?". El resto se descubre hablando.

## Estructuras de datos

### Biblia (la crea el Director; el jugador la ve al final)

```json
{
  "titulo": "...",
  "semilla": { "lugar": "isla", "causa": "tormenta", "complicacion": "herida en la pierna" },
  "brief": { "texto": "...", "puede_morir": true, "duracion_min_dias": 5, "duracion_max_dias": 14 },
  "premisa": "...",
  "reglas_mundo": ["realista, sin elementos sobrenaturales", "..."],
  "objetivo_final": "ser rescatada",
  "personaje": {
    "nombre": "Ilse Varga",
    "oficio": "bióloga marina", "edad": 50,
    "rasgo": "testaruda", "defecto": "miedo a la oscuridad",
    "voz": "frases cortas, ironía seca, minúsculas cuando está cansada",
    "descripcion_visual": "..."
  },
  "canal": {
    "tipo": "radio de onda corta en el refugio",
    "limitaciones": ["solo desde el refugio", "batería limitada", "interferencias de noche"]
  },
  "papel_jugador": "radioaficionado que captó la señal por casualidad",
  "secretos": [ { "id": "s1", "vago": "en la isla hubo alguien antes", "concretado": null, "revelado": false } ],
  "tipos_final": ["rescate", "muerte", "final_abierto"],
  "lugares": [ { "nombre": "refugio", "descripcion_visual": "..." } ]
}
```

### Estado del mundo (lo mantiene el código)

```json
{
  "hora_mundo": "2026-12-07T21:30:00",
  "dia_partida": 3,
  "ubicacion": "playa norte",
  "en_comunicador": false,
  "actividad": "buscando leña",
  "salud": 70,
  "heridas": [ { "tipo": "tobillo torcido", "efecto": "movimiento lento", "desde_dia": 2 } ],
  "recursos": { "agua_litros": 1.5, "comida_raciones": 3, "bateria_radio": 60 },
  "inventario": ["navaja", "linterna", "3 cerillas"],
  "objetivo_tramo": "conseguir fuego para la noche",
  "tension": 2,
  "dias_sin_evento": 1,
  "finalizada": false,
  "final": null
}
```

### Memoria narrativa (la mantiene el código)

```json
{
  "hechos": ["la cueva está al este del refugio", "el martes pasó un avión hacia el norte"],
  "hilos_abiertos": [ { "id": "h3", "texto": "humo en la isla de enfrente", "desde_dia": 2 } ],
  "semillas": [ { "id": "p1", "texto": "restos de un barco en la costa norte", "plantada_dia": 1, "usada": false } ],
  "resumen": "..."
}
```

### Respuesta del Personaje (JSON obligatorio)

```json
{
  "mensajes": [
    { "texto": "vale, ya tengo leña para un rato", "retraso_seg": 0 },
    { "texto": "pero ha pasado algo raro", "retraso_seg": 30 }
  ],
  "opciones": ["¿Qué ha pasado?", "Primero enciende el fuego"],
  "accion": { "descripcion": "volver al refugio por las rocas", "riesgo": "medio" },
  "cambios_estado": { "ubicacion": "refugio", "en_comunicador": true },
  "hechos_nuevos": ["hay huellas de bota en la arena"],
  "imagen": null,
  "siguiente_despertar": {
    "en_minutos": 60,
    "motivo": "ir a por leña",
    "mensaje_respaldo": "he vuelto. tengo leña, pero estoy empapada"
  }
}
```

- `retraso_seg`: varios mensajes seguidos con pausas, como si escribiera.
- `accion.riesgo`: el código tira los dados y el resultado se le da al Personaje (o al Director) en la siguiente llamada.
- `siguiente_despertar`: solo si se va; si sigue en el comunicador, es `null`. El `mensaje_respaldo` se usa si el PC no está disponible a esa hora.
- `imagen`: `{ "prompt": "...", "motivo": "..." }` o `null`. El código decide si se permite.

### Respuesta del Director

```json
{
  "evento": { "texto": "se acerca una tormenta desde el oeste", "visible_para_personaje": true, "cuando_minutos": 90 },
  "objetivo_tramo": "asegurar el refugio antes de la tormenta",
  "hilos_nuevos": [], "hilos_cerrados": ["h1"],
  "semillas_nuevas": ["el pescador del que habló la radio"],
  "secretos_concretados": [ { "id": "s1", "concretado": "un pescador vivió aquí hace años" } ],
  "cambios_estado": { "tension": 3 },
  "final": null,
  "notas_internas": "llevar hacia los restos del barco"
}
```

`final`: `null` o `{ "tipo": "rescate", "motivo": "..." }`. El código lo valida contra el reloj narrativo.

## Ciclo de juego

### Despertar programado

1. Vence un `wake_at` en el VPS.
2. El VPS pregunta al PC.
3. **PC libre** → aviso de 10 s → si no se cancela, genera con contexto fresco (incluyendo mensajes acumulados del jugador y resultados de dados) → guarda → push.
4. **PC apagado** → envía el `mensaje_respaldo` → push.
5. **GPU ocupada / jugando / cancelado** → reintenta durante un margen (p. ej. 15-30 min). Si sigue sin poder: respaldo, o "se ha cortado la señal" (el fallo técnico pasa a ser parte de la historia).

### Mensaje del jugador

1. La app envía el mensaje al VPS.
2. Personaje **en el comunicador** → generación con prioridad alta, con un retraso realista de "escribiendo…".
3. Personaje **ausente** → se guarda; lo leerá en el próximo despertar.
4. PC no disponible y personaje en el comunicador → no contesta hasta que el PC vuelva (o mensaje genérico de sin cobertura).

### Revisión del Director

- Cada N mensajes, cada X horas de tiempo de juego, o cuando ocurre algo clave (resultado de dados importante, objetivo de tramo cumplido, salud baja).
- Revisa estado, hilos y reloj narrativo; fija el siguiente objetivo de tramo; introduce eventos; decide si toca un final.

### Contexto para el LLM

- Biblia (completa para el Director; parte visible para el Personaje).
- Estado del mundo + hechos establecidos + hilos (el Personaje solo los que conoce).
- Resumen acumulado (se regenera cada N mensajes).
- Últimos mensajes literales (con 256K de contexto se puede ser generoso).

## Cola y prioridades (VPS)

Reparto justo entre usuarios (round robin) y, dentro de eso:

1. Respuesta a mensaje del jugador con el personaje en el comunicador.
2. Despertares programados.
3. Revisiones del Director.
4. Imágenes.
5. Resúmenes (cuando la GPU esté libre).

## Modelo de datos (SQLite)

- `usuarios` (id, nombre, hash_password/token, creado)
- `dispositivos` (usuario_id, token_fcm)
- `partidas` (id, usuario_id, titulo, estado, creada, terminada, biblia_json, estado_mundo_json, memoria_json, brief_json, partida_anterior_id)
- `mensajes` (id, partida_id, autor [personaje|jugador|sistema], texto, imagen_path, enviado_at, entregado, leido_por_personaje)
- `eventos` (id, partida_id, tipo [despertar|director|resumen|respuesta|imagen], wake_at, prioridad, payload_json, estado, intentos)
- `tiradas` (id, partida_id, accion, riesgo, resultado, at) — para depurar y para la biblia final
- `retos` (id, partida_id, tipo, reto_json, solucion_calculada, creado_at, entregado_at, vence_at, respuesta_jugador, respondido_at, resultado [correcto|parcial|incorrecto|tarde], aplicado)

## Decisiones tomadas

- **Partidas en inglés** de momento. Los prompts y los textos que maneja la IA van en un paquete por idioma (`prompts/en/`), de forma que el español se añada después sin tocar el código.
- **Interfaz en español e inglés** desde el principio, independiente del idioma de la partida.
- **Primero página web en KobaNet** (subdominio propio, tras Authelia mientras solo juegue el usuario). La app Android llega después y reutiliza esa web (Capacitor + FCM, como K-Mail).
- **Una sola instancia de Bonsai en la GPU**: Echo, Radio Slop y Anyone usan la misma entrada de Llama-Swap (`llama-bonsai2.5-27b-ptq1-shared`, un slot por programa, contexto unificado). Nadie carga su propio llama-server ni descarga el modelo.
- **GPU ocupada** = juego o pantalla completa, o uso de GPU alto y sostenido por algo que no sea llama-server (ACE-Step, ComfyUI, un juego). Que Bonsai esté trabajando para otro programa no es "ocupado": Anyone espera en su slot. La VRAM no sirve para decidirlo (Bonsai se queda cargado sin hacer nada).
- **JSON con `response_format` + esquema** de llama-server: la salida siempre es válida, sin reparaciones.
- **El aviso de 10 s** solo aparece en la primera generación tras un rato sin actividad; en mitad de una conversación, o sin nadie delante del PC, se genera sin aviso.
- **Multiusuario preparado desde el principio** (`usuario_id` en todo), pero se abre a otros en la fase 7.

## Fases de desarrollo

### Fase 0 — Prueba de generación
1. Estructura del repo (`pc/`, `vps/`, `comun/`, `prompts/en/`), entorno con uv, tests.
2. Entrada compartida de Bonsai en Llama-Swap (3 slots, contexto unificado), medir VRAM con Libra cargado; luego Echo y Radio Slop se pasan a ella desde sus chats (ver `Cambios en Echo y Radio Slop.md`).
3. Tablas de azar: lugar, causa, personaje (oficio, edad, rasgo, defecto), complicación, canal, papel del jugador.
4. Biblia por pasos con esquemas JSON + autorrevisión del Director.
5. Script de 20 biblias → página HTML para leerlas; medir tiempo, JSON válido y si salta el filtro.
6. Prueba de voz: el Personaje escribe 30-40 mensajes con un jugador simulado. Medir coherencia, voz propia y si es demasiado complaciente. Ajustar prompts.

### Fase 1 — Núcleo con chat web
1. Orquestador en el VPS: FastAPI + SQLite, modelo de datos completo, servicio OpenRC `anyone`.
2. Worker en el PC: HTTP solo en 10.0.0.2, llama a Llama-Swap, cola de una en una, arranque con Windows.
3. Contexto separado: lo que ve el Director y lo que ve el Personaje.
4. Estado del mundo, hechos establecidos, `cambios_estado` validados por el código, dados.
5. Web: lista de partidas, nueva partida con brief, chat. Interfaz ES/EN. Servicio en el hub de KobaNet.
6. Revisión simple del Director cada N mensajes.

### Fase 2 — Tiempo real
1. Scheduler de eventos (`wake_at`, prioridades, reintentos).
2. En el comunicador / ausente, mensajes acumulados, `retraso_seg` y "escribiendo…" en vivo (SSE).
3. Disponibilidad del PC: apagado (sin respuesta), GPU ocupada (nvidia-smi, pantalla completa, Radio Slop), respaldo o "sin señal".
4. Horas de silencio nocturno y velocidad del tiempo por partida.
5. Avisos al móvil sin app: Web Push (la web como PWA).

### Fase 3 — Director completo
1. Objetivo de tramo, hilos abiertos, semillas y secretos que se concretan tarde.
2. Control de tensión y heridas con efectos; la muerte avisa antes.
3. Reloj narrativo (mínimo/máximo) y finales validados por el código.
4. Resumen acumulado que se regenera cada N mensajes.
5. Fin de partida: ver la biblia del Director y continuar con una historia nueva.

### Fase 4 — Aviso en el PC
1. Detección: pantalla completa (`SHQueryUserNotificationState`), uso de GPU, usuario ausente.
2. Ventanita sin foco con cuenta atrás de 10 s, Cancelar / Posponer.
3. El VPS reprograma o usa el respaldo al cancelar.

### Fase 5 — Retos
1. Estructura del reto, plazos en el scheduler (`vence_at`).
2. Cálculo en Python con tolerancia; rúbrica evaluada por el Director.
3. Consecuencias con sus respaldos; límite de frecuencia; nada con plazo en horas de silencio.

### Fase 6 — App Android
1. Capacitor con la misma web, FCM (proyecto de Firebase de K-Mail).
2. Login propio por emparejamiento (como K-Mail); la ruta de la API sin Authelia.
3. Servicio nativo pequeño para confirmar la entrega del push al VPS (con la app cerrada, la notificación la muestra Android sin ejecutar código de la app).
4. Los plazos de los retos cuentan desde la entrega confirmada.

### Fase 7 — Multiusuario
1. Invitaciones, límite de partidas activas por usuario.
2. Cola justa (round robin) con prioridades.
3. Límites de contenido para otros usuarios.

### Fase 8 — Imágenes
1. ComfyUI con FLUX.2 Klein: descargar el LLM, generar, volver a cargarlo.
2. Pasada de visión: lo que se ve en la foto pasa a ser hechos establecidos.
3. Imágenes de referencia para la coherencia visual; límite de frecuencia.

### Fase 9 — Español y pulido
1. Paquete `prompts/es/` y prueba de calidad en español (en Radio Slop el español salió peor: medir antes de activarlo).
2. Ajustes de ritmo.
3. Integración en `install.sh` de KobaNet + guía, copia diaria de la base de datos.

## Decisiones pendientes

- Nombre definitivo (provisional: Anyone).
- Qué hacer si el jugador no contesta durante días (¿el personaje insiste, actúa solo, se rinde?).
- ¿Velocidad del tiempo configurable por partida (tiempo real vs. acelerado)?
- Contenido para otros usuarios: límites razonables dado que generan en tu GPU.
- Si el filtro del modelo molesta demasiado: buscar o crear una versión abliterated (vigilando que no se vuelva complaciente).
