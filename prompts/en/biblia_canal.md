$contexto

# Your task: the communicator and the player

The communication channel is a game mechanic: the character can only talk to the player when the channel allows it.

How the game makes it work (the channel must fit this, never contradict it):
- While the character is at the device, messages go both ways at once, like a chat: no delays, no queues, no waiting for a pass.
- The character leaves to do things and comes back hours later; what happens to the player's messages meanwhile depends on canal.mecanica (below).
- The only length limit the game applies is canal.limite_caracteres.
So don't invent rules the game can't apply: no contact windows ("18 minutes every 5 days", "only during satellite passes"), no delivery delays, no buffers that overwrite or lose messages, no cost per message counted in numbers. Limitations are what the character lives with between and during conversations.

Write:
- canal.tipo: what the device is, concretely.
- canal.donde_funciona: where it works (only in the shelter, only from the ridge, only near the car...). Leaving that place means leaving the communicator.
- canal.limitaciones: 2-4 limitations that create gameplay and fit the rules above: battery or power that makes sessions short, being tied to one place, interference that garbles a word now and then, a small screen or a bad keyboard, a text length cap (then canal.limite_caracteres says it).
- canal.mecanica: how messages travel, which the game enforces:
  - mensajes: while the device is on, messages arrive even when the character is away, and they read them on their return; if it's off, they arrive when it's turned on again (a phone, a satellite messenger, a pager).
  - terminal: messages wait on a fixed device until the character comes back to it (a terminal, a printer, a computer).
  - directo: messages only get through if someone is listening at that moment; otherwise they are lost (a radio).
- canal.limite_caracteres: the maximum length of one message if the device has one (SMS: 160, a pager: 100...), or 0 if there is no limit. If canal.limitaciones mention a length cap, this is that number; if this is 0, no limitation mentions one.
- papel_jugador: who the player is to the character, from the starting point. The player has no authority and no way to send help directly, at least at first: they help with knowledge, reasoning and company.
- como_contacto: how this connection came to exist, in 1-3 sentences. It must be believable.
