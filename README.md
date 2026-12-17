<div align="center">

# 📻 Anyone

**Alguien te escribe pidiendo ayuda. La historia no existe hasta que contestas.**

Una IA local inventa cada partida desde cero: el personaje, el lugar, el peligro y los secretos.<br>
Te escribe en tiempo real, se va cuando tiene cosas que hacer y vuelve cuando puede.

Aparcado desde diciembre de 2026, a la espera de un modelo local más capaz

**Español** · [English](README.en.md)

![El chat de Anyone, con una conversación de ejemplo](docs/images/anyone.png)

</div>

Anyone es un juego narrativo por mensajes. Un personaje atrapado en algún sitio (una isla, una base polar, un barco
a la deriva…) consigue contactar contigo y tú le ayudas a salir adelante escribiéndole lo que quieras, no solo
eligiendo opciones. No hay guion: la historia se escribe sobre la marcha con lo que pasa y lo que decidís entre los
dos, y ninguna partida se parece a otra.

## Cómo se juega

- **Tiempo real.** Podéis tener una conversación fluida y, de pronto, el personaje dice "voy a por leña" y no vuelve
  a escribir hasta una hora después. Sus mensajes llegan como notificación al móvil.
- **Texto libre.** Le escribes lo que quieras, cuando quieras. Si no está en el comunicador, lo leerá al volver.
- **Peligro real.** Heridas con efectos, recursos que se acaban y la muerte como posibilidad. Los dados los tira el
  código, no la IA, así que no todo sale bien.
- **Retos.** A veces te pedirá ayuda concreta: una cuenta, un conocimiento, una decisión urgente. Responder tarde o
  mal tiene consecuencias.
- **Un final a su debido tiempo.** Ni en dos días ni nunca. Al terminar puedes leer lo que estaba pasando de verdad
  y seguir con una historia nueva que parte de ese final.

## Cómo funciona

- **Director y Personaje.** El mismo modelo con dos papeles: el Director es el autor de la novela (planifica,
  siembra pistas, decide los giros y el final) y el Personaje es el único que te escribe, sabiendo solo lo que sabe
  él.
- **El código manda.** El estado del mundo, los hechos establecidos, los plazos y los dados viven en el código; la
  IA propone y el código valida.
- **Orquestador en el VPS.** Siempre encendido: guarda las partidas, programa cuándo vuelve cada personaje, reparte
  la GPU entre jugadores y envía las notificaciones.
- **Generación en el PC.** El modelo corre en local y se llama por WireGuard. Si el PC está apagado o la GPU
  ocupada (por ejemplo, jugando), el juego sigue con mensajes de respaldo ya escritos.
- **App Android** con lista de partidas, chat, notificaciones e imágenes ocasionales.

## Tecnología

- **Python** en el VPS (aiohttp, SQLite, Web Push) y en el PC.
- **Qwen4 35B A3B** en local, servido por [Strata](https://github.com/Niko1221/Strata) a través de Llama-Swap (endpoint compatible con OpenAI).
- **ComfyUI** con FLUX.2 Klein para las imágenes.
- **Android** con notificaciones FCM.

## Estado

Aparcado desde diciembre de 2026 hasta que haya un modelo local más capaz; los motivos y cómo retomarlo están en el diseño. Hechas la fase 0 (prueba de generación), la fase 1 (núcleo con chat web: ya se puede jugar en la página de KobaNet), la fase 2 (tiempo real: avisos al móvil con la web instalada, respaldos sin PC, horas de silencio y marcas de recibido y leído) y la fase 3 (Director completo: reloj narrativo, finales validados por el código, la muerte que avisa antes, heridas que evolucionan, resumen acumulado y, al terminar, la historia completa y la opción de continuarla). El diseño completo y el plan están en [Anyone.md](Anyone.md).
