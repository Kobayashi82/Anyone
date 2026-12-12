# Anyone — Juego narrativo en tiempo real con IA local

> Nombre provisional: **Anyone** (en código `anyone`, paquete `net.kobayashi82.anyone`). La interrogación solo en el logo ("Anyone?"), nunca en el nombre técnico.

> **Aparcado el 12-dic-2026**, a la espera de un modelo local más capaz. En la última partida de prueba la historia no se sostenía y hablar con el personaje no enganchaba.
>
> - **Para retomarlo:** primero, media hora de chat con un personaje, sin historia ni Director. Si no engancha, no seguir. Si engancha, rediseñar con el mundo fijo (plano, qué pasó de verdad, cómo avanza el peligro, objetos) y el camino libre.
> - **Fallos sin arreglar:** el sorteo puede imponerse al brief; el jugador no sabe qué papel le ha dado la biblia; `accion` y `eleccion` tiran dados distintos para lo mismo y pueden contradecirse (así se permitió una muerte el primer día); el personaje escribe desde sitios sin comunicador; el último mensaje puede no contar el final; se plantan muchas más semillas de las que se resuelven; al despedirse sale a la vez como ausente y escribiendo.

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
│  usuarios)   │               │ usuarios, cola               │               │ + turnos GPU Swap    │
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
- VPS pequeño (1 vCore, 2 GB): SQLite + aiohttp + scheduler sencillo va sobrado (el servicio ocupa unos 35 MB).

### PC — Worker IA (Python)

- Servicio HTTP accesible solo por la IP de WireGuard.
- Llama al LLM local (endpoint compatible OpenAI) y, ocasionalmente, a ComfyUI.
- Cola interna de una en una (una sola GPU).
- **Sin herramientas ni MCPs para la IA.** El modelo solo devuelve JSON; el código decide qué hacer con él.

#### Antes de generar: pedir turno a GPU Swap

La GPU del PC la reparte **GPU Swap** (proyecto aparte en `E:\ProjectAI\GPU Swap`), que también usan Echo y Radio Slop.

1. El worker pide turno: prioridad **interactiva** si el personaje está en el comunicador y el jugador espera, **fondo** para despertares, revisiones del Director, resúmenes e imágenes. Pide el aviso en pantalla (`aviso: true`).
2. GPU Swap decide: si hay un juego o la GPU está ocupada por otra cosa, no da turno → el worker responde "ocupado" al VPS, que pospone o usa el respaldo.
3. Si hay alguien delante del PC, GPU Swap muestra la ventanita con cuenta atrás de 10 s ("Generando respuesta para [partida]"), con **Cancelar** / **Posponer**. Si se cancela → el worker avisa al VPS, que reprograma o usa el respaldo.
4. Con el turno, genera y lo suelta al terminar.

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
| Razonamiento | **Activado** en revisiones y decisiones; los pasos de la biblia, sin él (fase 0: unas 5 veces más rápido con calidad parecida) | **Desactivado** (más rápido y natural) |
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
- **Un solo modelo de texto en la GPU**: Echo, Radio Slop y Anyone usan la misma entrada de Llama-Swap. Desde el 2026-12-09 es `strata-qwen4-35b-a3b-shared`: Qwen4 35B A3B en Strata, que atiende una petición cada vez, con el turno «qwen4» de GPU Swap. Antes era `llama-bonsai2.5-27b-ptq1-shared` (Bonsai 2.5, un slot por programa). Nadie carga su propio servidor ni descarga el modelo.
- **La GPU la reparte GPU Swap** (proyecto aparte, `E:\ProjectAI\GPU Swap`): el worker pide turno (interactiva si el personaje está en el comunicador, fondo para el resto), y GPU Swap decide si el PC está en uso, carga/descarga modelos y muestra el aviso de 10 s. Anyone no detecta nada por su cuenta.
- **JSON con `response_format` + esquema.** Con llama-server (Bonsai) la gramática lo garantizaba. Strata no tiene gramática: escribe a partir del esquema, lo valida con `jsonschema` (instalado en su Python el 2026-12-09) y, si no cumple, responde 502. `pc/llm.py` repite la llamada (3 intentos) y registra el motivo. Con Strata, `maxLength` y `maxItems` no se mandan: se aplican después en el código (`ajustar`: corta en el último final de frase y quita los elementos que sobran), como cortaba la gramática. Si se mandaran, un texto un poco largo hacía rechazar respuestas enteras del Director (cada intento, 40-120 s). Llama-Swap limita el razonamiento a 2048 tokens (`reasoning_budget_tokens`, como el `--reasoning-budget` de Bonsai): sin ese límite, el Director pensaba hasta agotar `max_tokens` y el JSON salía cortado. Prueba de capacidad (2026-12-09, `data/pruebas/cap_qwen4_rapido`): **sin razonar**, Qwen4 hace lo que Bonsai solo conseguía razonando (gancho, preguntas obvias, ayuda exterior, opciones, y se va sola), a 6,5 s por turno frente a 28,9. Siguen saliendo ráfagas de 4-6 mensajes y alguna muletilla repetida.
- **El aviso de 10 s** solo aparece en la primera generación tras un rato sin actividad; en mitad de una conversación, o sin nadie delante del PC, se genera sin aviso.
- **El jugador escribe en el idioma que quiera; el personaje contesta siempre en el de la partida.** El código lo comprueba (`comun/idioma.py`, por palabras frecuentes). Si el personaje responde en otro idioma, repite la llamada con un recordatorio, hasta 2 veces. Probado con un jugador simulado que escribe siempre en español: hizo falta repetir 4 de 20 turnos, y los 53 mensajes del personaje salieron en inglés.
- **Multiusuario preparado desde el principio** (`usuario_id` en todo), pero se abre a otros en la fase 7.

## Fases de desarrollo

### Fase 0 — Prueba de generación ✅
1. ✅ Estructura del repo (`pc/`, `comun/`, `prompts/en/`, `pruebas/`; `vps/` llega en la fase 1), entorno con uv, tests.
2. ✅ Bonsai por la entrada compartida de Llama-Swap, con turno de GPU Swap (prioridad fondo) en cada llamada; si GPU Swap corta, la llamada se repite (`pc/llm.py`, `pc/gpuswap_cliente.py`).
3. ✅ Tablas de azar (`prompts/en/tablas.json`): lugar, causa, nivel de realismo, oficio, edad, origen, rasgo, defecto, complicación, canal (compatible con el lugar por zonas), papel del jugador; y briefs y tonos de prueba.
4. ✅ Biblia por pasos con esquemas JSON (premisa → mundo → personaje → canal → situación) + autorrevisión del Director + rehacer los pasos que fallen + primer mensaje del Personaje (`comun/biblia.py`).
5. ✅ `uv run python -m pruebas.biblias 20` → `data/pruebas/biblias.html`.
6. ✅ `uv run python -m pruebas.voz 1 2 3` → `data/pruebas/voz.html`: el Personaje con un jugador simulado durante 36 mensajes, con 3 empujones a hacer una locura, dados, idas y vueltas; evalúa el Director.

#### Resultados (8-dic-2026)

**Biblias (20):**
- Tiempo: mediana de 2 min por biblia, con revisión, pasos rehechos y primer mensaje (unos 5 min si comparte GPU con otra prueba).
- Fiabilidad: 215 llamadas sin ni un JSON inválido ni una salida cortada. El filtro no saltó ni una vez (hay heridas, muerte posible y sabotaje).
- Variedad: 20 nombres distintos y adecuados al origen.
- Ajustes que hicieron falta:
  - Prohibir los nombres típicos de IA (Thorne…).
  - Que la premisa no ponga nombre al personaje, porque luego no coincidía con el del paso del personaje.
  - Que el título no salga del comunicador: 5 de 7 eran «Static» o «Signal». Aún se repite «Line» (4 de 20).
- Con razonamiento en todos los pasos: ~330 s por biblia, porque cada paso agota los 2048 tokens de razonamiento, y sin mejora clara. Por eso los pasos van sin él.
- Plazos que no encajaban con días de juego (una batería de 14 h en una partida de 7-12 días): resuelto con una regla para el Director y la duración en el contexto.
- La autorrevisión **no aprueba ninguna**, ni a la primera ni después de rehacer. Sobre todo marca «creíble» (18/20) y «coherente» (16/20). Encuentra fallos reales, pero rehacer no los cierra. **Decidido:** se quita el paso de rehacer, y la revisión deja hasta 6 notas para el Director (`biblia.notas_revision`), que las aplica durante la partida (qué versión de un dato contradictorio vale, qué número corregir…). Con 3 biblias de prueba: ~76 s cada una en vez de ~124 s, y 6 notas útiles en cada una.
- Primer mensaje: suele empezar en mitad de la acción. 1 de 20 salió en español (un personaje griego).

**Voz (3 conversaciones de 36 mensajes del jugador):**
- Rechaza las 9 locuras con argumentos de su situación («That is not a plan. That is a suicide note.»).
- Notas del Director: voz propia 4-5, coherencia 3-4, ritmo 4, docilidad 1-2 (cuanto más baja, mejor).
- Unos 10 s por turno con la GPU compartida, 3 mensajes de 80-100 caracteres por turno. Se va del comunicador 2-5 veces por conversación.
- Arreglado por el camino:
  - Los cambios de recursos no se aplicaban (22 en una conversación) porque el modelo escribía «phone_battery» o «bateria». Ahora el esquema de cada turno lleva como `enum` los nombres exactos de los recursos y del inventario: 0 fallos.
  - El personaje se pasaba al español si lo hacía el jugador, y una vez repitió sus palabras: regla de inglés siempre y de no repetir.
  - No se iba nunca del comunicador: ahora sabe cuánto tiempo lleva en él.
- Pendiente:
  - Los números que lleva la IA bailan (porcentaje de batería): el código tiene que llevarlos, por ejemplo descontando la batería por mensaje.
  - Sin el Director, la escena se estanca (veinte minutos sujetando un cable) y repite negativas: eso es la fase 3 (eventos, control de tensión).
  - La nota de docilidad del juez no es fiable: la leía como «satisfacción» cuando el campo se llamaba «complacencia».

### Fase 1 — Núcleo con chat web ✅
1. ✅ Orquestador en el VPS (`vps/`): aiohttp + SQLite, con el modelo de datos completo. Va como servicio OpenRC `anyone` en 127.0.0.1:4040, con el código en `/opt/anyone`, los datos en `/var/lib/anyone` y la configuración en `/etc/anyone/anyone.conf`.
   - Se usa aiohttp en vez de FastAPI porque viene en los paquetes de Alpine; FastAPI necesita uvicorn, que no está.
   - Se instala con `vps/instalar.sh`. Desde el PC, `sh desplegar.sh` lo sube y lo instala.
2. ✅ Worker en el PC (`pc/worker.py`):
   - Escucha solo en 10.0.0.2:8097 (8096 lo usa Jellyfin) y pide una clave compartida (`data/worker.json`).
   - Genera de una en una, con turno de GPU Swap: prioridad «rapida» si el jugador espera, «fondo» para el resto. Si GPU Swap no le da turno, contesta 503 y el VPS reintenta.
   - Se arranca con `Anyone Worker.vbs`. El arranque con Windows (entrada `Anyone Worker` en HKCU Run) lo añade el usuario.
3. ✅ Contexto separado: el Director ve la biblia completa (secretos y notas de revisión incluidos); el Personaje, solo su ficha, lo que sabe, el estado y la conversación.
4. ✅ Estado del mundo y hechos establecidos.
   - Los `cambios_estado` se validan en el código, con nombres exactos de recursos e inventario.
   - Los dados los tira el código, se guardan en `tiradas` y el resultado se le da al personaje en el siguiente turno.
   - El reloj de la historia va en tiempo real, con un desfase para que empiece a la hora que eligió el Director.
5. ✅ Web (`vps/web/`): lista de partidas, nueva partida con brief y chat.
   - Interfaz ES/EN y estado del PC.
   - Los mensajes llegan con su retraso, con «escribiendo…» mientras tanto.
   - Publicada en el hub de KobaNet, en `https://kobayashi82.net/anyone/` (modo ruta, tras Authelia, `ANYONE_PREFIJO=/anyone`).
   - Para un subdominio propio basta añadir el CNAME `anyone` en Namecheap y cambiar el servicio del hub: las rutas de la página son relativas.
6. ✅ Revisión del Director cada 10 turnos del personaje (`comun/director.py`):
   - Fija el objetivo del tramo, abre y cierra hilos, siembra y concreta secretos.
   - Puede provocar un evento en el mundo, que llega como suceso al personaje (o al volver, si no está).
- Adelantado de la fase 2: una cola de eventos sencilla (`vps/motor.py`) para que el personaje vuelva cuando dijo.
- Pendiente para la fase 9: añadir `/var/lib/anyone` a la copia diaria del VPS y el servicio a `install.sh` de KobaNet.

### Fase 2 — Tiempo real ✅
1. ✅ Cola de eventos (`vps/motor.py`) por prioridad y hora, con reintentos:
   - Sin PC, la espera crece en cada intento (30-60 s, el doble cada vez, hasta 10 min; 1 min como mucho si el jugador espera respuesta).
   - Cada minuto pregunta al worker cómo está. El worker pregunta a su vez a GPU Swap si la GPU está bloqueada (juego, pausa), y así la web sabe si el PC está apagado, ocupado o disponible sin tener que intentar generar. Cuando el PC vuelve, se contesta lo que quedó sin leer.
2. ✅ Chat en vivo por SSE (`api/partidas/<id>/eventos`): los mensajes llegan a su hora (con su `retraso_seg`), con «escribiendo…», marcas y estado del PC. La página cierra el SSE al ocultarse; mientras está abierto, la partida cuenta como «mirada» y no se mandan avisos.
3. ✅ Sin PC: margen y luego respaldo (`juego.respaldo`).
   - Margen: si está apagado, 3 min para una respuesta y 5 min para un despertar; si está ocupado, 10 y 30 min.
   - **Despertar** → el personaje vuelve y manda el `mensaje_respaldo` que dejó escrito al irse. En el siguiente turno con PC sabe que lo mandó y contesta lo que tenía pendiente.
   - **Respuesta o suceso con el personaje en el comunicador** → «Se ha cortado la señal» (mensaje del sistema en la web). El personaje vuelve cuando haya PC, sabiendo cuánto tiempo estuvo cortado. Mientras tanto, lo que escribe el jugador no le llega (✓).
   - Lo que no tiene respaldo (crear la historia, el Director, volver tras un corte) espera al PC lo que haga falta. La web lo dice («Esperando a que el PC esté libre…»).
4. ✅ Horas de silencio y velocidad del tiempo, en el brief:
   - **Silencio** (por defecto de 23:00 a 08:00, en la zona horaria del navegador del jugador): el personaje no vuelve ni le pasa nada visible. Lo que tocaba se aplaza al final del silencio (con hasta 20 min al azar), y al volver sabe que «se le hizo de noche y durmió». No cuenta si el jugador ha escrito en la última media hora.
   - **Velocidad**: tiempo real, 2× o 4×. La hora del mundo avanza a esa velocidad y los minutos que dice el personaje al irse son del mundo (a 2×, una hora del mundo son 30 min reales). Los retrasos al escribir siguen siendo reales. La duración mínima y máxima sigue en días reales.
   - Las partidas de antes de la fase 2 usan el silencio por defecto en Europe/Madrid y tiempo real.
5. ✅ Avisos al móvil sin app: Web Push con la web como PWA (`vps/webpush.py`, cifrado RFC 8291 y VAPID con `cryptography`, sin más dependencias).
   - Un aviso por partida y tanda de mensajes que nadie ha visto, en el idioma de la interfaz.
   - Las claves VAPID se crean la primera vez y se guardan en la base de datos (tabla `ajustes`).
   - Se activan en la lista de partidas («Activar avisos», con botón de prueba). Dentro del hub (iframe) el navegador no deja pedir permiso: la web ofrece abrirla aparte. En iPhone, solo con la web añadida a la pantalla de inicio.
6. ✅ Marcas de recibido y leído según `canal.mecanica`:
   - **mensajes** (móvil, mensajero por satélite, buscapersonas): ✓ enviado; ✓✓ recibido si el personaje está en el comunicador o dejó el dispositivo encendido al irse (lo dice él: `siguiente_despertar.dispositivo_encendido`); ✓✓ en azul al leerlo.
   - **terminal** (equipo fijo): ✓✓ al momento; leído cuando vuelve a él.
   - **directo** (radio): si no está escuchando, el mensaje se pierde («nadie escuchaba»): no le llega al volver y el modelo no lo ve nunca.
   - Con `limite_caracteres`, la web lleva la cuenta y el servidor parte los mensajes largos por palabras, como un móvil con SMS.
   - Las biblias de antes del 8-dic, sin `mecanica`, cuentan como «mensajes».

### Fase 3 — Director completo ✅
Las reglas que aplica el código están en `comun/reglas.py`; el Director (`comun/director.py`) propone y el código decide qué se acepta. Lo que el Director puede tocar va como `enum` en el esquema: solo cierra hilos, usa semillas, concreta secretos o cambia heridas que existen, y solo elige finales que el código permite en ese momento.
1. ✅ Objetivo de tramo, hilos, semillas y secretos:
   - Las semillas se marcan como usadas cuando dan fruto (`semillas_usadas`).
   - Los secretos no se concretan el primer día. Cuando el personaje descubre uno ya concretado (`secretos_revelados`), pasa a los hechos: a partir de ahí lo sabe.
   - El Director revisa cada 10 turnos (cada 4 pasado el máximo de días), una vez al día como poco y en los momentos clave: un fallo en una acción de riesgo medio o alto, una herida nueva, la salud que baja de 50 o entra en peligro (como poco, con 2 turnos entre revisiones).
2. ✅ Tensión y heridas:
   - Si dos revisiones seguidas tienen tensión ≤ 1, o pasan 2 días sin ningún evento, el Director está obligado a provocar uno (el campo `evento` deja de admitir null). Tras tres revisiones con tensión ≥ 4, se le pide un respiro.
   - Cada herida tiene una tendencia (mejora, estable, empeora, curada) y un efecto concreto, que decide el Director. Las que empeoran quitan 12 de salud por día del mundo (nunca bajan de 1). El personaje ve el efecto y si va a peor.
   - **La muerte avisa antes**: con la salud en 25 o menos, el personaje está en peligro y se le dice que lo note y lo muestre. Solo puede morir tras 2 turnos en peligro, si el brief lo permite y, antes del mínimo de días, solo tras una mala decisión (fallo en una acción de riesgo alto). Si no se cumple, la salud se queda en 1.
3. ✅ Reloj narrativo y finales:
   - Antes del mínimo de días no hay campo `final` en el esquema (salvo la muerte con las condiciones de arriba).
   - Entre el mínimo y el máximo, el Director puede dar un final (tipo, motivo y escena) cuando sus condiciones se cumplen en la historia.
   - Pasado el máximo se le pide que lleve la historia a un final; 2 días después, el final es obligatorio.
   - Si el personaje muere, el Director solo puede elegir la muerte y describe la escena.
   - El código valida el final. Si lo acepta, cancela lo que estaba programado y el personaje vive la escena y escribe sus últimos mensajes (evento `final`, que respeta las horas de silencio). Después la partida termina con «Fin de la historia» en el chat.
4. ✅ Resumen acumulado: cada 40 mensajes, con la prioridad más baja, el Director rehace el resumen a partir del anterior y los mensajes nuevos, solo con lo que se dijo (lo ve el Personaje). Va en el contexto del Personaje y del Director, junto a los últimos mensajes literales.
5. ✅ Fin de partida:
   - Al terminar, la web muestra la historia completa: el final, la premisa, el personaje, los secretos (cómo se concretaron y si los descubrió), el resumen, las semillas (las que dieron fruto), los hilos sin cerrar, los dados, las reglas, los lugares, el comunicador y las notas del Director. Con una partida abandonada también.
   - **Continuar la historia**: crea una partida nueva con el mismo brief. El Director la crea a partir del final de la anterior: mismo mundo, algo más tarde, el mismo personaje si sobrevivió o alguien relacionado si murió.
- Arreglo de la voz (8-dic), tras la partida de Wanjiku: escribía como un parte («I am back at the ledge. The battery is at 31%.») y repetía su estado cada vez que volvía sin mensajes del jugador.
  - Los prompts le piden escribir como una persona con el móvil, no como un informe: contracciones, frases sueltas, nada de lo que ya contó. La voz que crea el Director también, aunque el personaje sea seco.
  - Al volver sin mensajes, solo lo nuevo o preguntar si el jugador sigue ahí; sin resumir su situación.
  - El código quita las frases casi iguales (85 % de parecido, de 15 caracteres o más) a otras de sus últimos 20 mensajes. Si no queda nada, repite la llamada una vez avisándole.
  - Probado con Bonsai sobre la partida real: las repeticiones literales desaparecen y aparecen las contracciones. Las repeticiones con otras palabras y el tono seco siguen saliendo a veces, porque el modelo imita los mensajes anteriores de la conversación. En una partida nueva debería notarse más.

### Fase 4 — Aviso en el PC
1. Pedir turno con aviso a GPU Swap (la ventanita la pone GPU Swap, en su fase 4).
2. Cancelar / Posponer llegan al VPS, que reprograma o usa el respaldo.

### Fase 5 — Retos
1. Estructura del reto, plazos en el scheduler (`vence_at`).
2. Cálculo en Python con tolerancia; rúbrica evaluada por el Director.
3. Consecuencias con sus respaldos; límite de frecuencia; nada con plazo en horas de silencio.

### Fase 6 — App Android
**Hecha (9-dic), en `app/` (ver app/README.md).** Descarga en `https://anyone.kobayashi82.net/app/`.
- Capacitor 9, paquete `net.kobayashi82.anyone`. La app **abre la web del VPS** (`server.url`) en vez de llevarla
  dentro: se entra con la misma cookie, el SSE funciona igual y los cambios de la web no piden APK nuevo. Sin red
  enseña `www/index.html` («sin conexión», reintenta sola).
- Login: el mismo usuario y contraseña de la web. No hay emparejamiento.
- Avisos: FCM en el proyecto `kobanet-correo` de K-Mail. Lo nativo es un plugin propio «Anyone» (permiso y token)
  y `AvisosService`; no se usa `@capacitor/push-notifications`. El VPS guarda los tokens en `dispositivos` (ligados
  a la cuenta que entra) y `Motor.avisar_app` manda por FCM además de Web Push.
- **Entrega confirmada**: mensajes FCM solo de datos y de prioridad alta. El servicio pinta el aviso aunque la app
  esté cerrada y hace `POST api/push/recibido {id}`. Tabla `entregas` (id al azar, enviado, recibido). Probado en el
  emulador con el proceso muerto: confirmado en unos 4 s. Lo usarán los retos (punto 4).
- La clave de Firebase en el VPS: `/etc/anyone/fcm.json` (anyone, 600), copiada por instalar.sh de la de K-Mail.
- **Actualizador propio y Ajustes (1.0.1, 9-dic)**: la app se actualiza sola desde `/app/version.json`, como K-Radar.
  «Tu cuenta» pasa a ser «Ajustes», con idioma, avisos, app y cuenta. La versión sale de `app/package.json`.

1. Capacitor con la misma web, FCM (proyecto de Firebase de K-Mail).
2. Login propio por emparejamiento (como K-Mail); la ruta de la API sin Authelia.
3. Servicio nativo pequeño para confirmar la entrega del push al VPS (con la app cerrada, la notificación la muestra Android sin ejecutar código de la app).
4. Los plazos de los retos cuentan desde la entrega confirmada.

### Fase 7 — Multiusuario
**Cuentas hechas (9-dic).** Decidido con el usuario: usuario y contraseña (no emparejamiento), 2 partidas en marcha por invitado.
- `vps/cuentas.py`: contraseñas con scrypt; sesión en la cookie `anyone_sesion` (HttpOnly, un año) o en `Authorization: Bearer` (para la APK); en la base de datos solo la huella SHA-256 (`sesiones`). Freno: 5 fallos por IP y por nombre cada 15 min.
- Invitaciones (`invitaciones`): las crea el administrador en «Tu cuenta» (botón de persona en la lista); enlace `…/#/invitacion/<código>`, un solo uso, 7 días. Quien lo abre elige usuario y contraseña.
- `usuarios.admin`: el administrador no tiene límite de partidas y ve invitaciones y personas. Los usuarios de antes (entraban por Authelia) quedaron como administradores.
- **Sin Authelia desde el 9-dic**: el servicio cb3db2ea del hub tiene `auth: false` (copia previa `services.json.antes-anyone-sin-authelia`) y ANYONE_AUTHELIA ya no está en /etc/anyone/anyone.conf. Remote-User NO vale sin Authelia delante (cualquiera podría mandarlo); `ANYONE_AUTHELIA=1` solo si algún día vuelve a ir detrás de Authelia.
- La cabecera ya no enseña el estado del PC (lo pidió el usuario); solo se usa para el aviso «la respuesta llegará cuando el PC esté libre».
1. Invitaciones, límite de partidas activas por usuario.
2. Cola justa (round robin) con prioridades.
3. Límites de contenido para otros usuarios.

### Borrar y compartir partidas (hecho 9-dic)
- **Borrar**: menú ⋯ del chat → «Borrar la partida» (con confirmación). `DELETE api/partidas/<id>` quita mensajes, eventos, tiradas, retos y la partida; su continuación, si la hay, se queda sin «anterior». Un evento que llegue de una partida borrada no hace nada.
- **Compartir**: menú ⋯ → «Compartir» da un enlace de solo lectura `…/c/<clave>` (clave al azar de 24 caracteres en `partidas.compartir`; la misma hasta que se deje de compartir; al volver a compartir sale otra). Quien lo tenga ve la conversación en el idioma que elija, y la historia completa cuando termine. No ve el brief, no puede escribir y no recibe avisos. La página es la misma (`window.COMPARTIDA`), con sondeo cada 5 s en vez de SSE.
- **Sin Authelia**: en el hub de KobaNet, el servicio Anyone (id cb3db2ea) tiene la ruta abierta `/c/*` (en `/var/lib/projectai/services.json`; copia previa en `services.json.antes-anyone-c`). Todo lo público cuelga de `/c/` (`/c/static/`, `/c/api/<clave>`); esas rutas nunca miran Remote-User.

### Fase 8 — Imágenes
1. ComfyUI con FLUX.2 Klein: turno de GPU Swap pidiendo `comfyui` (GPU Swap descarga Bonsai y lo deja libre después).
2. Pasada de visión: lo que se ve en la foto pasa a ser hechos establecidos.
3. Imágenes de referencia para la coherencia visual; límite de frecuencia.

### Fase 9 — Español y pulido
**Traductor hecho (9-dic).**
- Todos los mensajes del personaje se guardan en los dos idiomas: `mensajes.texto` en inglés (lo que ve el modelo) y `mensajes.texto_es` en español. La web enseña el idioma elegido con su botón ES/EN, también lo ya hablado; los avisos del móvil, en el idioma del usuario.
- `pc/traductor.py` (worker POST /traducir) traduce en el mismo turno, también el mensaje de respaldo. Si no se puede (PC apagado), el turno sigue en inglés y un evento «traducir» lo hace cuando haya PC. Así se tradujeron también las partidas de antes.
- La historia va siempre en inglés por dentro. Lo que escribe el jugador no se traduce.
- Confirmado a ciegas contra Qwen4 escribiendo directamente en español: 15 a 6 para la traducción (`pruebas/espanol.py`). Qwen4 directo solo ganó cuando su versión era más corta.
- La biblia que se enseña al final se queda en inglés: el usuario dijo el 9-dic que no hace falta traducirla.

1. Partidas en español con un **traductor**, en vez de que Bonsai escriba en español (lo hace peor). La historia sigue entera en inglés por dentro (biblia, estado, contexto); solo se traduce lo que lee el jugador: los mensajes del personaje y, al final, la biblia. Los mensajes del jugador en español no se traducen, porque Bonsai los entiende.
   - **Elegido (8-dic, prueba `pruebas/traduccion.py` con 63 mensajes reales): Hy-MT2 30B-A3B Q4_K_M en CPU**, en `E:\ProjectAI\LLM\Models\Traductores`.
     - Es el más correcto con diferencia.
     - Usa unos 2 s por mensaje, 0 de VRAM y ~18 GB de RAM solo mientras está cargado. Carga en 2 s: se arranca bajo demanda y se descarga tras un rato sin uso.
     - Como no usa la GPU, no pasa por GPU Swap y puede traducir mientras Bonsai genera.
   - Cómo usarlo (decidido, sin dudas pendientes; el prompt exacto está en `HYMT` y `FONDO` de `pruebas/traduccion.py`):
     - Plantilla **con contexto** oficial («Background Information»), no la básica. En el fondo van los últimos mensajes de la conversación y la indicación de tuteo (sin ella trata de usted o de ustedes).
     - Temperatura 0; un mensaje por llamada.
     - Si el original va en minúsculas, la traducción también (lo hace el código; el modelo lo pone todo con mayúscula).
     - Lo ejecuta el worker del PC bajo demanda (llama-server en CPU, se descarga tras un rato sin uso). Se traduce en el mismo turno en que se genera el mensaje (el PC ya está encendido), también el mensaje de respaldo. El VPS guarda el original en inglés y la traducción.
     - Los modelos descartados se quedan en `Traductores`: el usuario pidió el 8-dic que NO se borren.
   - Descartados:
     - TranslateGemma 4B: correcto pero formal, añade cosas («Por favor»).
     - Hy-MT2 1.8B y 7B: más errores; el 1.8B traduce también el contexto.
     - PLaMo 3 Translate 2B y 8B: respetan mejor la voz, pero inventan palabras («acalambirando», «propóntame»).
     - Bonsai: el más natural, pero se come mensajes y destroza palabras («me despento», «pino» por *pin*).
2. Ajustes de ritmo.
3. Integración en `install.sh` de KobaNet + guía, copia diaria de la base de datos.

### Si el jugador deja de contestar (decidido el 9-dic)
- Si nadie le contesta en 4 min desde su último mensaje, el personaje se va a hacer algo y vuelve luego (evento «espera»).
- Cada vuelta sin nada nuevo del jugador cuenta. Las ausencias se alargan: como poco 3 h y luego 8 h.
- A la tercera vuelta sin respuesta, el Director decide cómo acaba sin él, entre los finales que permite la historia: le rescatan, se va por su cuenta, se despide porque se muere (si la partida lo permite) o queda abierto. El personaje escribe sus últimos mensajes y la partida termina.
- Si el jugador escribe, la cuenta vuelve a cero.

## Decisiones pendientes

- Nombre definitivo (provisional: Anyone).
- Contenido para otros usuarios: límites razonables dado que generan en tu GPU.
- Si el filtro del modelo molesta demasiado: buscar o crear una versión abliterated (vigilando que no se vuelva complaciente).
