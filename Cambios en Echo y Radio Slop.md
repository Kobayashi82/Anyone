# Bonsai compartido en Llama-Swap: cambios en Echo y Radio Slop

Archivo temporal: cuando los dos chats lo hayan hecho, se borra.

## Por qué

Hoy hay dos Bonsai 2.5 distintos: Echo usa la entrada `llama-bonsai2.5-27b-ptq1-avatar` de Llama-Swap (8082) y Radio
Slop arranca su propio llama-server en el 8190 mientras escribe. Con Anyone serían tres programas pidiendo el mismo
modelo. Llama-Swap solo tiene una entrada cargada a la vez: si cada programa pide una entrada distinta, descarga y
recarga Bonsai en cada cambio, y si alguien arranca un llama-server aparte, hay dos copias en 12 GB.

Solución: **una sola entrada compartida** en Llama-Swap, con un slot por programa y contexto unificado. Una copia en
VRAM, cada programa en su slot, y desde fuera se puede saber si Bonsai está trabajando (`/upstream/<modelo>/slots`).

## Orden

1. **Chat de Anyone** (antes que nada, con Radio Slop parado): añade la entrada compartida a
   `E:\ProjectAI\LLM\Llama-Swap\config.yaml`, reinicia Llama-Swap sin matar otros llama-server, mide VRAM con Libra
   cargado y deja anotado aquí abajo el nombre final y el contexto. La entrada `-avatar` se queda hasta que Echo cambie.
2. **Chat de Echo**: pegar el texto de su apartado.
3. **Chat de Radio Slop**: pegar el texto de su apartado.
4. Cuando los dos estén, el chat de Anyone quita la entrada `-avatar` y borra este archivo.

Entrada compartida (se rellena en el paso 1):
- Nombre: `llama-bonsai2.5-27b-ptq1-shared` (con `:nothink` igual que ahora)
- Slots: 3, `--kv-unified`
- Contexto total: _pendiente de medir_

---

## Para el chat de Echo

> Vamos a compartir Bonsai entre Echo, Radio Slop y Anyone (un proyecto nuevo) con una sola entrada en Llama-Swap,
> para que no se descargue y recargue al cambiar de programa ni haya dos copias en la GPU. La entrada ya está creada
> en `E:\ProjectAI\LLM\Llama-Swap\config.yaml`: `llama-bonsai2.5-27b-ptq1-shared` (3 slots, `--kv-unified`, mismo
> muestreo y filtros `:nothink` que la de avatar).
>
> Cambios:
> 1. En `core/echo/config.py` (y donde haga falta en Ajustes o docs) pasa el modelo por defecto de
>    `llama-bonsai2.5-27b-ptq1-avatar:nothink` a `llama-bonsai2.5-27b-ptq1-shared:nothink`. Si ya hay un config del
>    usuario guardado con el nombre viejo, migra el nombre.
> 2. Echo ya no es el único que usa Bonsai: Radio Slop y Anyone pueden estar generando a la vez en sus slots. Revisa
>    si hay algo que dé por hecho que el modelo está libre (tiempos de espera, "cargando modelo", descargarlo desde
>    Echo). Echo no debe descargar el modelo nunca, porque cortaría a los otros.
> 3. Prueba una conversación y mira la VRAM con Libra cargado.
> 4. Actualiza CLAUDE.md, docs y tu memoria (la memoria dice que Radio Slop no usa Llama-Swap: ya sí). Commit y push.
>
> Cuando acabes, dímelo para que el chat de Anyone quite la entrada `-avatar`.

---

## Para el chat de Radio Slop

> Vamos a compartir Bonsai entre Radio Slop, Echo y Anyone (un proyecto nuevo) con una sola entrada en Llama-Swap
> (http://localhost:8082/v1), para que no haya dos copias de Bonsai en la GPU y desde fuera se sepa cuándo está
> trabajando. La entrada ya existe en `E:\ProjectAI\LLM\Llama-Swap\config.yaml`:
> `llama-bonsai2.5-27b-ptq1-shared` (3 slots, `--kv-unified`; `:nothink` desactiva el razonamiento).
>
> Ahora `Productor.escribir` (radio/productor.py) arranca su propio llama-server en el 8190 con `servidor(...)` y lo
> cierra al terminar. Cambios:
> 1. Que `guionista.Modelo` hable con Llama-Swap en vez del 8190, con el modelo compartido. `puerto_llm` y
>    `bonsai`/`bonsai_modelo` de config.py dejan de hacer falta para el texto (mira si algo más los usa).
> 2. **Mismo comportamiento que ahora**: el llama-server propio arrancaba sin parámetros de muestreo (los de llama.cpp
>    por defecto) y sin razonamiento configurado, mientras que la entrada de Llama-Swap fija temp 1.0, top-p 0.95,
>    top-k 20, min-p 0, presence-penalty 1.5 y reasoning-budget 2048. Manda en cada petición los parámetros con los
>    que se han afinado los textos (y `:nothink` si no usaba razonamiento), para que los diálogos no cambien.
> 3. **La VRAM al pasar a música y voz**: antes, al terminar de escribir se cerraba el llama-server y quedaba la GPU
>    libre para ACE-Step y Libra. Ahora no se puede descargar el modelo desde Radio Slop, porque Echo o Anyone pueden
>    estar usándolo. Mide si ACE-Step + Libra caben con Bonsai cargado (~6-8 GB). Si no caben, dímelo antes de
>    decidir nada: hay que pensarlo entre los tres proyectos.
> 4. `hay_prisa()`/`parar` cortaban el servidor propio; revisa que sigan funcionando cortando solo la petición.
> 5. Ojo: el script "Close" de Llama-Swap mata todos los llama-server. Para reiniciar Llama-Swap, para solo
>    llama-swap.exe y su powershell y luego Llama-Swap.vbs.
> 6. Prueba una tanda en Mix, actualiza docs/DISENO.md y tu memoria, commit y push.
