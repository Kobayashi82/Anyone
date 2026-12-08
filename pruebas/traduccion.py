"""Prueba de traductores locales: mensajes reales del personaje (inglés) → español de España.

Cada candidato se arranca en su propio llama-server (CPU o GPU), traduce los mismos mensajes en orden (con los
mensajes anteriores como contexto) y se mide el tiempo. Bonsai, por la entrada compartida, sirve de referencia.

    uv run python -m pruebas.traduccion [nombres...]     (sin nombres: todos)
    uv run python -m pruebas.traduccion --solo-html

Casos: data/pruebas/traduccion_casos.json. Salida: data/pruebas/traduccion/<nombre>.json y traduccion.html.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from pruebas.comun import DATOS, e, pagina

SERVIDOR = r"E:\ProjectAI\LLM\Llama-CPP\llama-server.exe"
MODELOS = Path(r"E:\ProjectAI\LLM\Models\Traductores")
PUERTO = 8099
SALIDA = DATOS / "traduccion"

CANDIDATOS = {
    # nombre: (archivo, capas en GPU, tipo de prompt)
    "translategemma-4b-gpu": ("translategemma-4b-it-Q4_K_M.gguf", 99, "gemma"),
    "translategemma-4b-cpu": ("translategemma-4b-it-Q4_K_M.gguf", 0, "gemma"),
    "hymt2-1.8b-gpu": ("Hy-MT2-1.8B-Q8_0.gguf", 99, "hymt"),
    "hymt2-1.8b-cpu": ("Hy-MT2-1.8B-Q8_0.gguf", 0, "hymt"),
    "hymt2-7b-cpu": ("Hy-MT2-7B-Q4_K_M.gguf", 0, "hymt"),
    "hymt2-30b-a3b-cpu": ("Hy-MT2-30B-A3B-Q4_K_M.gguf", 0, "hymt"),
    "plamo3-2b-gpu": ("plamo-3-translate-2b-Q4_K_M.gguf", 99, "plamo"),
    "plamo3-2b-cpu": ("plamo-3-translate-2b-Q4_K_M.gguf", 0, "plamo"),
    "plamo3-8b-cpu": ("plamo-3-translate-8b-Q4_K_M.gguf", 0, "plamo"),
    "bonsai": (None, None, "bonsai"),
}

GEMMA = ("You are a professional English (en) to Spanish (es) translator. Your goal is to accurately convey the meaning "
         "and nuances of the original English text while adhering to Spanish grammar, vocabulary, and cultural "
         "sensitivities.\nProduce only the Spanish translation, without any additional explanations or commentary. "
         "Please translate the following English text into Spanish:\n\n\n{texto}")

# La plantilla oficial de Hy-MT2 con contexto («Background Information»), tal cual: es la elegida para el 30B-A3B
# (fase 9 de Anyone.md). El 1.8B traduce también el contexto, pero el 1.8B está descartado.
HYMT = ("[Background Information]\n{fondo}\n\nPlease translate the following text into Spanish, taking the provided "
        "background information into consideration.\n\n[Source Text]\n{texto}")

# Sin la indicación de tuteo trata al jugador de usted o de ustedes
FONDO = ("Text messages in a survival story between two strangers. In Spanish they address each other informally "
         "(tú, never usted or ustedes). Recent conversation:\n{contexto}")

BONSAI = ("Translate this text message into Spanish from Spain. It is written by {nombre}, a character in a survival "
          "story, texting a stranger. Their voice: {voz}\nKeep the tone, register, length, capitalization and "
          "punctuation of the original. Recent conversation, for context:\n{contexto}\n\nText to translate:\n{texto}")


def _post(ruta: str, datos: dict, timeout: float = 300) -> dict:
    req = urllib.request.Request(f"http://127.0.0.1:{PUERTO}{ruta}", json.dumps(datos).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def _contexto(caso: dict) -> str:
    return "\n".join(f"{'Them' if m['autor'] == 'jugador' else caso['nombre'].split()[0]}: {m['texto']}"
                     for m in caso["antes"])


def traducir(tipo: str, caso: dict, historial: list[tuple[str, str]]) -> tuple[str, int]:
    """Devuelve (traducción, tokens generados)."""
    if tipo == "gemma":
        prompt = f"<start_of_turn>user\n{GEMMA.format(texto=caso['texto'])}<end_of_turn>\n<start_of_turn>model\n"
        d = _post("/completion", {"prompt": prompt, "temperature": 0, "n_predict": 400, "stop": ["<end_of_turn>"]})
        return d["content"].strip(), d.get("tokens_predicted", 0)
    if tipo == "hymt":
        fondo = FONDO.format(contexto=_contexto(caso))
        d = _post("/v1/chat/completions", {"messages": [{"role": "user", "content": HYMT.format(fondo=fondo,
                                                                                              texto=caso["texto"])}],
                                          "temperature": 0, "max_tokens": 400})
        return d["choices"][0]["message"]["content"].strip(), d["usage"]["completion_tokens"]
    if tipo == "plamo":
        mensajes = []
        for original, traduccion in historial[-4:]:  # sus traducciones anteriores de esta conversación
            mensajes += [{"role": "user", "content": original}, {"role": "assistant", "content": traduccion}]
        mensajes.append({"role": "user", "content": caso["texto"]})
        d = _post("/v1/chat/completions", {"messages": mensajes, "temperature": 0, "max_tokens": 400,
                                          "chat_template_kwargs": {"source_lang": "en", "target_lang": "es"},
                                          "stop": ["<|plamo:tag|>", "<|plamo:bos|>"]})
        return d["choices"][0]["message"]["content"].strip(), d["usage"]["completion_tokens"]
    if tipo == "bonsai":
        from pc.llm import Bonsai
        llm = Bonsai(registro=False)
        r = llm([{"role": "user", "content": BONSAI.format(nombre=caso["nombre"], voz=caso["voz"],
                                                           contexto=_contexto(caso), texto=caso["texto"])}],
                {"type": "object", "properties": {"traduccion": {"type": "string"}}, "required": ["traduccion"]},
                pensar=False, nombre="traduccion", max_tokens=400)
        return r.datos.get("traduccion", ""), r.tokens_salida
    raise ValueError(tipo)


def vram_mib() -> int:
    out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                         capture_output=True, text=True).stdout
    return int(out.strip().splitlines()[0])


def probar(nombre: str, casos: list[dict]) -> dict:
    archivo, ngl, tipo = CANDIDATOS[nombre]
    proceso = None
    vram_antes = vram_mib()
    t_carga = 0.0
    if archivo:
        args = [SERVIDOR, "-m", str(MODELOS / archivo), "--port", str(PUERTO), "-c", "8192", "-ngl", str(ngl),
                "--jinja", "-t", "8"]
        if tipo == "plamo":
            args.append("--no-prefill-assistant")
        t0 = time.monotonic()
        proceso = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        while True:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{PUERTO}/health", timeout=2) as r:
                    if r.status == 200:
                        break
            except OSError:
                pass
            if proceso.poll() is not None:
                raise RuntimeError(f"{nombre}: llama-server se ha cerrado (¿arquitectura no soportada?)")
            time.sleep(0.5)
        t_carga = time.monotonic() - t0
    vram = vram_mib() - vram_antes
    resultados = []
    historial: dict[str, list] = {}
    try:
        for i, caso in enumerate(casos):
            h = historial.setdefault(caso["conv"], [])
            t0 = time.monotonic()
            texto, tokens = traducir(tipo, caso, h)
            seg = time.monotonic() - t0
            h.append((caso["texto"], texto))
            resultados.append({"traduccion": texto, "segundos": round(seg, 2), "tokens": tokens})
            print(f"   {nombre} {i + 1}/{len(casos)} {seg:.1f} s", flush=True)
    finally:
        if proceso:
            proceso.terminate()
            proceso.wait(20)
    segs = [r["segundos"] for r in resultados]
    return {"nombre": nombre, "archivo": archivo, "gpu": bool(ngl), "carga_seg": round(t_carga, 1),
            "vram_mib": vram if ngl else 0, "segundos_medio": round(sum(segs) / len(segs), 2),
            "segundos_max": max(segs),
            "tokens_seg": round(sum(r["tokens"] for r in resultados) / max(0.01, sum(segs)), 1),
            "resultados": resultados}


def html(casos: list[dict], pruebas: list[dict]) -> str:
    resumen = "".join(
        f"<tr><td>{e(p['nombre'])}</td><td class='num'>{p['segundos_medio']}</td><td class='num'>{p['segundos_max']}"
        f"</td><td class='num'>{p['tokens_seg']}</td><td class='num'>{p['vram_mib']}</td>"
        f"<td class='num'>{p['carga_seg']}</td></tr>" for p in pruebas)
    filas = []
    for i, c in enumerate(casos):
        celdas = "".join(f"<tr><td class='suave'>{e(p['nombre'])}</td><td>{e(p['resultados'][i]['traduccion'])}</td>"
                         f"<td class='num suave'>{p['resultados'][i]['segundos']}</td></tr>" for p in pruebas
                         if i < len(p["resultados"]))
        filas.append(f"<div class='caja'><h3>{e(c['nombre'])} · {e(c['conv'])}</h3><p><b>{e(c['texto'])}</b></p>"
                     f"<table>{celdas}</table></div>")
    return pagina("Anyone — prueba de traductores", (
        "<h1>Anyone — traductores locales (inglés → español)</h1>"
        f"<p class='sub'>{len(casos)} mensajes reales del personaje, en orden y con contexto. Tiempos por mensaje.</p>"
        "<table><tr><th>Modelo</th><th class='num'>s medio</th><th class='num'>s máx</th><th class='num'>tok/s</th>"
        "<th class='num'>VRAM MiB</th><th class='num'>carga s</th></tr>" + resumen + "</table>" + "".join(filas)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("nombres", nargs="*")
    ap.add_argument("--solo-html", action="store_true")
    args = ap.parse_args()
    casos = json.loads((DATOS / "traduccion_casos.json").read_text(encoding="utf-8"))
    SALIDA.mkdir(parents=True, exist_ok=True)
    if not args.solo_html:
        for nombre in args.nombres or list(CANDIDATOS):
            archivo = SALIDA / f"{nombre}.json"
            if archivo.exists():
                continue
            print(f"[{time.strftime('%H:%M:%S')}] {nombre}", flush=True)
            try:
                p = probar(nombre, casos)
            except Exception as ex:  # noqa: BLE001 — que un candidato roto no pare el resto
                print(f"   {nombre} falla: {ex}", flush=True)
                continue
            archivo.write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"   {nombre}: {p['segundos_medio']} s/mensaje, {p['tokens_seg']} tok/s, VRAM {p['vram_mib']} MiB",
                  flush=True)
    orden = list(CANDIDATOS)
    pruebas = sorted((json.loads(f.read_text(encoding="utf-8")) for f in SALIDA.glob("*.json")),
                     key=lambda p: orden.index(p["nombre"]) if p["nombre"] in orden else 99)
    (DATOS / "traduccion.html").write_text(html(casos, pruebas), encoding="utf-8")
    print("Página:", DATOS / "traduccion.html")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
