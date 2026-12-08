#!/bin/sh
# Sube el orquestador al VPS y lo instala (o actualiza) con vps/instalar.sh. Se ejecuta en el PC (Git Bash):
#   sh desplegar.sh
# La primera vez manda la clave del worker (data/worker.json) por la entrada estándar; luego ya está en el VPS.
set -eu
cd "$(dirname "$0")"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/anyone"
cp -R comun prompts vps "$tmp/anyone/"
find "$tmp/anyone" -name __pycache__ -type d -prune -exec rm -rf {} +
# Finales de línea LF (el working tree de Windows puede tenerlos CRLF)
find "$tmp/anyone" -type f \( -name '*.py' -o -name '*.md' -o -name '*.json' -o -name '*.js' -o -name '*.css' \
	-o -name '*.html' -o -name '*.sh' -o -name '*.svg' -o -name '*.webmanifest' \) -exec sed -i 's/\r$//' {} +
tar czf "$tmp/anyone.tgz" -C "$tmp/anyone" .
scp -q "$tmp/anyone.tgz" VPS:/tmp/anyone.tgz
python -c "import json; print(json.load(open('data/worker.json'))['clave'])" | ssh VPS \
	'rm -rf /tmp/anyone && mkdir /tmp/anyone && tar xzf /tmp/anyone.tgz -C /tmp/anyone &&
	 doas -n sh /tmp/anyone/vps/instalar.sh /tmp/anyone; rm -rf /tmp/anyone /tmp/anyone.tgz'
