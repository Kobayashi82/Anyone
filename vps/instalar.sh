#!/bin/sh
# Instala o actualiza el orquestador de Anyone en el VPS (Alpine, OpenRC). Idempotente.
#   doas sh instalar.sh <carpeta con comun/ prompts/ vps/>
# La clave del worker se pide la primera vez (o se toma de WORKER_CLAVE) y queda en /etc/anyone/anyone.conf.
set -eu

ORIGEN=${1:?Uso: instalar.sh <carpeta del código>}
DESTINO=/opt/anyone
DATOS=/var/lib/anyone
CONF=/etc/anyone/anyone.conf

apk add --quiet python3 py3-aiohttp py3-cryptography tzdata

if ! id anyone >/dev/null 2>&1; then
	adduser -S -D -H -h "$DATOS" -s /sbin/nologin -G nogroup anyone
fi

# Código: se reemplaza entero (nada de datos dentro)
mkdir -p "$DESTINO.nuevo"
cp -R "$ORIGEN/comun" "$ORIGEN/prompts" "$ORIGEN/vps" "$DESTINO.nuevo/"
find "$DESTINO.nuevo" -name __pycache__ -type d -prune -exec rm -rf {} +
rm -rf "$DESTINO.viejo"
[ -d "$DESTINO" ] && mv "$DESTINO" "$DESTINO.viejo"
mv "$DESTINO.nuevo" "$DESTINO"
chown -R root:root "$DESTINO"
chmod -R a+rX,go-w "$DESTINO"
rm -rf "$DESTINO.viejo"

mkdir -p "$DATOS" /etc/anyone
chown anyone:nogroup "$DATOS"
chmod 750 "$DATOS"
# El APK de Android (lo sube app/compilar.ps1 -Publicar) y la página que lo descarga: /app/
install -d -o root -g nogroup -m 755 "$DATOS/app"

# Avisos a la app (FCM): la clave de la cuenta de servicio del proyecto de Firebase de K-Mail (kobanet-correo)
if [ -f /etc/projectai/fcm.json ]; then
	install -o anyone -g nogroup -m 600 /etc/projectai/fcm.json /etc/anyone/fcm.json
fi

if [ ! -f "$CONF" ]; then
	CLAVE=${WORKER_CLAVE:-}
	if [ -z "$CLAVE" ]; then
		printf 'Clave del worker del PC (data/worker.json): '
		read -r CLAVE
	fi
	CLAVE=$(printf '%s' "$CLAVE" | tr -d '\r\n ')

	umask 077
	cat > "$CONF" <<EOF
# Anyone: orquestador (lo lee /etc/init.d/anyone)
ANYONE_DB=$DATOS/anyone.db
ANYONE_HOST=127.0.0.1
ANYONE_PUERTO=4040
ANYONE_PREFIJO=/anyone
WORKER_URL=http://10.0.0.2:8097
WORKER_CLAVE=$CLAVE
EOF
	chown root:nogroup "$CONF"
	chmod 640 "$CONF"
fi

cat > /etc/init.d/anyone <<'EOF'
#!/sbin/openrc-run
# Anyone: orquestador del juego (API + página) en 127.0.0.1:4040, publicado por Caddy en /anyone/ tras Authelia.

description="Anyone, juego narrativo por mensajes"
supervisor=supervise-daemon
command=/usr/bin/python3
command_args="-m vps"
command_user="anyone:nogroup"
directory=/opt/anyone
output_log=/var/log/anyone.log
error_log=/var/log/anyone.log
respawn_delay=10
respawn_max=0

[ -r /etc/anyone/anyone.conf ] && { set -a; . /etc/anyone/anyone.conf; set +a; }
export PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

depend() {
	need net
	after projectai-wg
}

start_pre() {
	checkpath -f -o anyone:nogroup -m 0640 /var/log/anyone.log
}
EOF
chmod 755 /etc/init.d/anyone
rc-update add anyone default >/dev/null 2>&1 || true
rc-service anyone restart
echo "Anyone instalado en $DESTINO (datos en $DATOS)"
