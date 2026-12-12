package net.kobayashi82.anyone;

import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageInstaller;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import org.json.JSONObject;

/**
 * La app se actualiza sola desde <servidor>/app/ (como K-Radar): lee version.json (lo escribe app/compilar.ps1
 * -Publicar), descarga el APK y se lo pasa al instalador de Android (una sesión de PackageInstaller), que pide
 * confirmación. Android solo lo acepta firmado con la misma clave y con un versionCode mayor.
 */
final class Actualizador {

    /** El progreso de la descarga (0..1) y cómo acaba: lo recibe el plugin y lo pasa a la web. */
    interface Oyente {
        void progreso(float hecho);
    }

    /** Lo que avisa el instalador al acabar (null: ya no hay nadie escuchando). */
    static volatile Instalado alAcabar;

    interface Instalado {
        void acabado(boolean ok, String error);
    }

    private Actualizador() { }

    static long codigoActual(Context ctx) {
        try {
            PackageInfo p = ctx.getPackageManager().getPackageInfo(ctx.getPackageName(), 0);
            return Build.VERSION.SDK_INT >= 28 ? p.getLongVersionCode() : p.versionCode;
        } catch (Exception e) {
            return 0;
        }
    }

    static String versionActual(Context ctx) {
        try {
            return ctx.getPackageManager().getPackageInfo(ctx.getPackageName(), 0).versionName;
        } catch (Exception e) {
            return "?";
        }
    }

    /** Con la cookie de la WebView: Authelia está delante de todo Anyone y, sin su sesión, redirige a su página. */
    static HttpURLConnection abrir(String url) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        c.setInstanceFollowRedirects(false);
        String cookie = android.webkit.CookieManager.getInstance().getCookie(url);
        if (cookie != null) c.setRequestProperty("Cookie", cookie);
        return c;
    }

    /** version.json publicado: {version, code, size}. */    static JSONObject publicada(Context ctx) throws Exception {
        HttpURLConnection c = abrir(ctx.getString(R.string.servidor) + "app/version.json");
        try {
            c.setConnectTimeout(10000);
            c.setReadTimeout(15000);
            c.setUseCaches(false);
            if (c.getResponseCode() != 200) throw new Exception("HTTP " + c.getResponseCode());
            try (InputStream in = c.getInputStream()) {
                java.io.ByteArrayOutputStream b = new java.io.ByteArrayOutputStream();
                byte[] buf = new byte[4096];
                int n;
                while ((n = in.read(buf)) >= 0) b.write(buf, 0, n);
                return new JSONObject(b.toString("UTF-8"));
            }
        } finally {
            c.disconnect();
        }
    }

    /** Android 8+ pregunta una vez si esta app puede instalar apps. */
    static boolean puedeInstalar(Context ctx) {
        return ctx.getPackageManager().canRequestPackageInstalls();
    }

    static Intent permiso(Context ctx) {
        return new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + ctx.getPackageName()))
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
    }

    /** Descarga el APK a una sesión del instalador y la entrega (en un hilo aparte: tarda). */
    static void instalar(Context ctx, long tamano, Oyente oyente) throws Exception {
        Context app = ctx.getApplicationContext();
        PackageInstaller instalador = app.getPackageManager().getPackageInstaller();
        int sesion = -1;
        HttpURLConnection c = abrir(app.getString(R.string.servidor) + "app/Anyone.apk");
        try {
            c.setConnectTimeout(10000);
            c.setReadTimeout(60000);
            c.setUseCaches(false);
            if (c.getResponseCode() != 200) throw new Exception("HTTP " + c.getResponseCode());
            long largo = c.getContentLengthLong() > 0 ? c.getContentLengthLong() : tamano;
            PackageInstaller.SessionParams p = new PackageInstaller.SessionParams(
                    PackageInstaller.SessionParams.MODE_FULL_INSTALL);
            p.setAppPackageName(app.getPackageName());
            if (largo > 0) p.setSize(largo);
            if (Build.VERSION.SDK_INT >= 31) {
                p.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED);
            }
            sesion = instalador.createSession(p);
            try (PackageInstaller.Session s = instalador.openSession(sesion)) {
                try (InputStream in = c.getInputStream();
                     OutputStream out = s.openWrite("Anyone.apk", 0, largo > 0 ? largo : -1)) {
                    byte[] buf = new byte[64 * 1024];
                    long hecho = 0;
                    long ultimo = 0;
                    int n;
                    while ((n = in.read(buf)) >= 0) {
                        out.write(buf, 0, n);
                        hecho += n;
                        long ahora = System.currentTimeMillis();
                        if (largo > 0 && ahora - ultimo > 150) {
                            ultimo = ahora;
                            oyente.progreso((float) hecho / largo);
                        }
                    }
                    s.fsync(out);
                }
                oyente.progreso(1f);
                // -- El instalador añade su respuesta al intent: tiene que ser mutable (Android 12+)
                int flags = PendingIntent.FLAG_UPDATE_CURRENT
                        | (Build.VERSION.SDK_INT >= 31 ? PendingIntent.FLAG_MUTABLE : 0);
                PendingIntent respuesta = PendingIntent.getBroadcast(app, 0,
                        new Intent(app, Receptor.class).setPackage(app.getPackageName()), flags);
                s.commit(respuesta.getIntentSender());
            }
        } catch (Exception e) {
            if (sesion >= 0) {
                try { instalador.abandonSession(sesion); } catch (Exception ignorado) { }
            }
            throw e;
        } finally {
            c.disconnect();
        }
    }

    /**
     * Tras actualizarse, Android cierra la app y no deja que se abra sola desde el fondo (Android 10+): un aviso
     * discreto, «Anyone actualizada a X · toca para abrir». MY_PACKAGE_REPLACED solo llega a la propia app.
     */
    public static class Actualizada extends BroadcastReceiver {
        @Override
        public void onReceive(Context ctx, Intent intent) {
            if (!Intent.ACTION_MY_PACKAGE_REPLACED.equals(intent.getAction())) return;
            android.app.NotificationManager nm = ctx.getSystemService(android.app.NotificationManager.class);
            nm.createNotificationChannel(new android.app.NotificationChannel("app", ctx.getString(R.string.canal_app),
                    android.app.NotificationManager.IMPORTANCE_LOW));
            PendingIntent abrir = PendingIntent.getActivity(ctx, 1,
                    new Intent(ctx, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
                    PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
            androidx.core.app.NotificationCompat.Builder b = new androidx.core.app.NotificationCompat.Builder(ctx, "app")
                    .setSmallIcon(R.drawable.ic_stat_anyone)
                    .setColor(androidx.core.content.ContextCompat.getColor(ctx, R.color.anyone_acento))
                    .setContentTitle(ctx.getString(R.string.actualizada, versionActual(ctx)))
                    .setContentText(ctx.getString(R.string.actualizada_abrir))
                    .setAutoCancel(true)
                    .setContentIntent(abrir);
            try {
                androidx.core.app.NotificationManagerCompat.from(ctx).notify("actualizada", 1, b.build());
            } catch (SecurityException ignorado) { }  // sin permiso de notificaciones: nada
        }
    }

    /** La respuesta del instalador: enseñar su pantalla de confirmación, o cómo ha acabado. */
    public static class Receptor extends BroadcastReceiver {
        @Override
        public void onReceive(Context ctx, Intent intent) {
            int estado = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE);
            if (estado == PackageInstaller.STATUS_PENDING_USER_ACTION) {
                Intent confirmar = Build.VERSION.SDK_INT >= 33
                        ? intent.getParcelableExtra(Intent.EXTRA_INTENT, Intent.class)
                        : intent.getParcelableExtra(Intent.EXTRA_INTENT);
                if (confirmar == null) return;
                confirmar.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                try {
                    ctx.startActivity(confirmar);
                } catch (Exception e) {
                    avisar(false, "No se pudo abrir el instalador");
                }
            } else if (estado == PackageInstaller.STATUS_SUCCESS) {
                avisar(true, null);
            } else if (estado == PackageInstaller.STATUS_FAILURE_ABORTED) {
                avisar(false, null);  // dijo que no: sin error
            } else {
                String detalle = intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE);
                avisar(false, "Android no instaló la actualización (" + (detalle != null ? detalle : "código " + estado) + ")");
            }
        }

        private static void avisar(boolean ok, String error) {
            Instalado i = alAcabar;
            if (i != null) i.acabado(ok, error);
        }
    }
}
