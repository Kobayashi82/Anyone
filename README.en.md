<div align="center">

# 📻 Anyone

**Someone writes to you asking for help. The story doesn't exist until you answer.**

A local AI makes up every game from scratch: the character, the place, the danger and the secrets.<br>
They write to you in real time, leave when they have things to do and come back when they can.

On hold since December 2026, waiting for a more capable local model

[Español](README.md) · **English**

![The Anyone chat, with a sample conversation (in Spanish)](docs/images/anyone.png)

</div>

Anyone is a narrative game played through messages. A character stranded somewhere (an island, a polar base, a
drifting ship…) manages to reach you, and you help them get through it by writing whatever you want, not just
picking options. There is no script: the story is written as it goes, from what happens and what the two of you
decide, and no two games are alike.

## How it plays

- **Real time.** You can be in the middle of a lively chat and suddenly the character says "going to get firewood"
  and doesn't write again for an hour. Their messages arrive as phone notifications.
- **Free text.** Write whatever you want, whenever you want. If they're away from the radio, they'll read it when
  they're back.
- **Real danger.** Injuries with effects, supplies running out and death as a possibility. The dice are rolled by
  the code, not the AI, so not everything goes well.
- **Challenges.** Sometimes they'll ask for specific help: a calculation, a piece of knowledge, an urgent decision.
  Answering late or wrong has consequences.
- **An ending in due time.** Not in two days, and not never. When it ends you can read what was really going on and
  carry on with a new story that starts from that ending.

## How it works

- **Director and Character.** The same model in two roles: the Director is the novel's author (plans, plants clues,
  decides twists and the ending) and the Character is the only one who writes to you, knowing only what they know.
- **The code is in charge.** World state, established facts, deadlines and dice live in the code; the AI proposes
  and the code validates.
- **Orchestrator on the VPS.** Always on: stores the games, schedules when each character comes back, shares the
  GPU between players and sends the notifications.
- **Generation on the PC.** The model runs locally and is called over WireGuard. If the PC is off or the GPU is busy
  (gaming, for example), the game goes on with fallback messages written in advance.
- **Android app** with a game list, chat, notifications and the occasional picture.

## Technology

- **Python** on the VPS (aiohttp, SQLite, Web Push) and on the PC.
- **Qwen4 35B A3B** running locally, served by [Strata](https://github.com/Niko1221/Strata) through Llama-Swap (OpenAI-compatible endpoint).
- **ComfyUI** with FLUX.2 Klein for pictures.
- **Android** with FCM notifications.

## Status

On hold since December 2026 until there is a more capable local model; the reasons and how to pick it up again are in the design document. Phases 0 (generation test), 1 (core with web chat: it can already be played on the KobaNet page), 2 (real time: phone notifications with the web page installed, fallbacks without the PC, quiet hours and delivered/read marks) and 3 (full Director: narrative clock, endings validated by the code, death that warns first, evolving injuries, a running summary and, at the end, the whole story and the option to continue it) are done. The full design and plan (in Spanish) are in [Anyone.md](Anyone.md).
