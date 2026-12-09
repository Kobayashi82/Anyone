# Anyone? para Android

La misma web de `https://anyone.kobayashi82.net/` dentro de una app (Capacitor 9, paquete `net.kobayashi82.anyone`),
con avisos que llegan aunque la app esté cerrada y que confirman su entrega al VPS.

- **La página no va dentro del APK**: la app abre la web del VPS (`server.url` en `capacitor.config.json`). Los cambios
  de la web llegan sin sacar otro APK. Solo se lleva dentro `www/index.html`, la pantalla «sin conexión».
- **Se entra igual que en la web**: usuario y contraseña, con la sesión en la cookie de la WebView.
- **Avisos**: la web detecta la app (`Capacitor.isNativePlatform()`) y, en vez de Web Push, usa el plugin nativo
  «Anyone» (`MainActivity.java`), que pide el permiso y da el token de FCM. La web lo manda a `api/dispositivos`.
- **Confirmar la entrega**: el VPS (`vps/fcm.py`) manda mensajes FCM *solo de datos* y de prioridad alta. Android
  despierta `AvisosService.java` aunque la app esté cerrada. El servicio pinta el aviso y hace
  `POST api/push/recibido {id}`, que rellena `entregas.recibido`. Con mensajes *notification*, Android los pintaría
  sin ejecutar nada de la app y no habría forma de saberlo. Al tocar el aviso se abre esa partida.
- **Firebase**: el proyecto `kobanet-correo`, el mismo de K-Mail, donde la app es otra app Android.
- **Se actualiza sola** (como K-Radar): al abrirse mira `/app/version.json`. Si hay una versión con `code` mayor,
  la lista lo avisa y en Ajustes → App está «Actualizar». `Actualizador.java` descarga el APK con progreso y se lo pasa
  al instalador de Android (sesión de `PackageInstaller`). La primera vez Android pide permiso para instalar apps; al
  volver de esa pantalla, sigue sola. Después Android cierra la app y un aviso discreto («Anyone actualizada a X ·
  toca para abrirla», canal «La app») la vuelve a abrir. Android solo acepta la misma firma y un `versionCode` mayor.
- **Ajustes** (botón del engranaje, `#/ajustes`): idioma, avisos, app (versión, actualizar, ajustes de Android para
  MIUI) y cuenta. Es la web, así que en el navegador sale igual, pero sin la sección «App».

## Lo que no está en git

| Archivo | Qué es | Dónde guardarlo |
|---|---|---|
| `android/app/google-services.json` | Configuración de Firebase de la app | Se vuelve a bajar de la consola de Firebase (Configuración del proyecto → Tus apps → Anyone) |
| `android/keystore/anyone.jks` + `android/keystore.properties` | La firma del APK y su contraseña | **Vaultwarden**. Sin ellos no se puede actualizar la app instalada: habría que desinstalarla |
| `/etc/anyone/fcm.json` (en el VPS) | Clave de la cuenta de servicio de Firebase | La copia `vps/instalar.sh` desde `/etc/projectai/fcm.json` (la de K-Mail) |

## Compilar y publicar

Hace falta en el PC: Node 24, JDK 21 y el SDK de Android con `JAVA_HOME` y `ANDROID_HOME` de usuario (como K-Mail).
La primera vez, `npm install` en esta carpeta.

```powershell
powershell -ExecutionPolicy Bypass -File app\compilar.ps1              # deja app\dist\Anyone-<versión>.apk
powershell -ExecutionPolicy Bypass -File app\compilar.ps1 -Publicar    # y lo sube a https://anyone.kobayashi82.net/app/
```

Para sacar una versión nueva basta con subir `version` en `package.json`. `build.gradle` saca de ahí `versionName`
y `versionCode` (mayor·10000 + menor·100 + parche). El APK y su `version.json` (con `code` y `sha256`) quedan en
`/var/lib/anyone/app` y los sirve el propio servidor de Anyone (`/app/`, `/app/version.json`). Las apps instaladas
se actualizan desde ahí.

## Instalar en el móvil

1. Abre `https://anyone.kobayashi82.net/app/` en el móvil, descarga el APK y ábrelo. Android pedirá permitir
   instalar apps de esa fuente.
2. Entra con tu usuario y contraseña.
3. Pulsa **Activar avisos**, en la lista o en Ajustes (el engranaje). «Probar» manda uno de prueba.
4. **Xiaomi (MIUI)**: Ajustes → Aplicaciones → Anyone? → *Inicio automático* activado y *Ahorro de batería: Sin
   restricciones*. Sin eso, al quitar la app de recientes MIUI la detiene y los avisos no llegan hasta abrirla. En la
   app, Ajustes → App → «Ajustes de Android» abre esa ficha.
5. Las versiones siguientes se instalan desde la propia app; esta primera instalación es la única a mano.

## Probar contra un servidor local

Para probar el actualizador: compila dos versiones de depuración (misma firma de depuración), instala la menor y
deja la mayor en la carpeta `ANYONE_APP` del servidor local con su `version.json`.

Cambia a mano `server.url` en `capacitor.config.json` a `http://10.0.2.2:4041/` y añade `"cleartext": true`.
Cambia también `servidor` en `android/app/src/main/res/values/strings.xml`. Luego `npx cap sync android` y
`assembleDebug`. En el emulador (`kdtest`, imagen *google_apis*, que trae FCM), `10.0.2.2` es el PC. Después
**devuélvelo todo como estaba** antes de compilar la versión de verdad.

Al reinstalar o tras un *force-stop*, Android no entrega avisos FCM hasta que se abre la app una vez. Es normal.
