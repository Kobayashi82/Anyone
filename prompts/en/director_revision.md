# The story bible (only you know all of it)

$biblia

# Notes you wrote when you reviewed the bible

$notas_revision

# Narrative clock

Day $dia of the story (it should end between day $min_dias and day $max_dias).
$reloj
Endings possible right now: $finales

# Current state of the world

$estado
$peligro

# What has been established

Facts:
$hechos

Open threads:
$hilos

Planted seeds (details that can pay off later):
$semillas

Your earlier internal notes:
$notas_director

# The story so far (summary)

$resumen

# Recent conversation

$conversacion

# Your task: review and steer

You are reviewing the story so far, as its author. Decide what the story needs next:
- evento: something that happens in the world, or null. Use it when things have been quiet for too long (tension low, the scene going in circles), or when the world would naturally react. It must follow the world's rules and, ideally, grow from a seed or an open thread. visible_para_personaje: true if the character notices it; cuando_minutos: how soon it happens (0 = now).
- objetivo_tramo: the most urgent short-term goal for the character now, given what happened.
- hilos_nuevos / hilos_cerrados: open questions that appeared or got resolved (close them by id).
- semillas_nuevas: new small details to plant for later payoffs. semillas_usadas: the ids of seeds that have now paid off in the story.
- secretos_concretados: only if the story is ready, decide what one of the vague secrets really is, consistent with everything lived so far. At most one, and rarely.
- secretos_revelados: the id of a decided secret the character has now really found out in the conversation (not just suspected). Only then.
- heridas: for each injury that changed, its tendencia (mejora, estable, empeora, curada) and its efecto now, in concrete terms (what the character can't do or does slower). Untreated wounds get infected, rest and care help, and nothing heals by magic. An injury that gets worse drains the character's health over time.
- hechos_nuevos: facts that are now established and must not be contradicted.
- tension: 0-5, how tense the story is right now.
- notas_internas: a few lines for your future self (where to take the story, what to avoid).
- final (only if the field exists): null, or the ending the story has truly reached: tipo, motivo (which conditions are met in the story) and escena (what happens in this final moment, in one or two concrete sentences, for the character to live it). An ending must be earned by what happened, never come out of nowhere.

No deus ex machina, no rescue out of nowhere. Keep the story alive: if it stalls, complicate it.
$obligacion
