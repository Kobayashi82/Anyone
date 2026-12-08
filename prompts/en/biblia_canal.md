$contexto

# Your task: the communicator and the player

The communication channel is a game mechanic: the character can only talk to the player when the channel allows it.
Write:
- canal.tipo: what the device is, concretely.
- canal.donde_funciona: where and when it works (only in the shelter, only from the ridge, only during satellite passes...).
- canal.limitaciones: 2-4 limitations that create gameplay (battery, range, time windows, interference, text length...).
- canal.mecanica: how messages travel, which the game enforces:
  - mensajes: messages are stored until the device receives them, and the character reads them later (a phone, a satellite messenger, a pager).
  - terminal: messages wait on a fixed device until the character comes back to it (a terminal, a printer, a computer).
  - directo: messages only get through if someone is listening at that moment; otherwise they are lost (a radio).
- canal.limite_caracteres: the maximum length of one message if the device has one (SMS: 160, a pager: 100...), or 0 if there is no limit.
- papel_jugador: who the player is to the character, from the starting point. The player has no authority and no way to send help directly, at least at first: they help with knowledge, reasoning and company.
- como_contacto: how this connection came to exist, in 1-3 sentences. It must be believable.
