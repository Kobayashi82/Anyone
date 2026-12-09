package net.kobayashi82.anyone;

import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.util.Log;
import android.webkit.CookieManager;
import androidx.annotation.NonNull;
import androidx.core.app.NotificationCompat;
import androidx.core.app.NotificationManagerCompat;
import androidx.core.content.ContextCompat;
import com.google.firebase.messaging.FirebaseMessagingService;
import com.google.firebase.messaging.RemoteMessage;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import org.json.JSONObject;

/**
 * Los avisos de Anyone. El VPS (vps/fcm.py) manda mensajes FCM SOLO DE DATOS y de prioridad alta: Android despierta
 * este servicio aunque la app esté cerrada, y aquí se pinta el aviso y se confirma la entrega
 * (POST api/push/recibido {id}: el plazo de los retos cuenta desde ahí). Datos: id, partida, titulo, texto, n, url.
 */
public class AvisosService extends FirebaseMessagingService {

    private static final String TAG = "AnyoneAvisos";
    static final String CANAL = "mensajes";
    private static final String PREFS = "anyone";
    private static final String ACTIVADOS = "avisos";

    static void crearCanal(Context ctx) {
        NotificationChannel c = new NotificationChannel(CANAL, ctx.getString(R.string.canal_avisos),
                NotificationManager.IMPORTANCE_HIGH);
        c.setDescription(ctx.getString(R.string.canal_avisos_desc));
        c.enableVibration(true);
        c.enableLights(true);
        c.setLightColor(ContextCompat.getColor(ctx, R.color.anyone_acento));
        c.setLockscreenVisibility(NotificationCompat.VISIBILITY_PRIVATE);
        ctx.getSystemService(NotificationManager.class).createNotificationChannel(c);
    }

    static boolean activados(Context ctx) {
        return ctx.getSharedPreferences(PREFS, MODE_PRIVATE).getBoolean(ACTIVADOS, false);
    }

    static void marcarActivados(Context ctx, boolean si) {
        ctx.getSharedPreferences(PREFS, MODE_PRIVATE).edit().putBoolean(ACTIVADOS, si).apply();
    }

    @Override
    public void onMessageReceived(@NonNull RemoteMessage mensaje) {
        Map<String, String> d = mensaje.getData();
        String entrega = d.get("id");
        if (!activados(this)) return;  // se desactivaron en este móvil: ni se pinta ni se confirma
        crearCanal(this);
        boolean visible = pintar(d);
        if (visible && entrega != null) confirmar(entrega);
    }

    /** Pinta el aviso; false si Android no deja enseñarlo (notificaciones desactivadas). */
    private boolean pintar(Map<String, String> d) {
        NotificationManagerCompat nm = NotificationManagerCompat.from(this);
        if (!nm.areNotificationsEnabled()) return false;
        NotificationChannel canal = getSystemService(NotificationManager.class).getNotificationChannel(CANAL);
        if (canal != null && canal.getImportance() == NotificationManager.IMPORTANCE_NONE) return false;

        String titulo = valor(d, "titulo", "Anyone?");
        String texto = valor(d, "texto", "");
        int n = 1;
        try { n = Integer.parseInt(valor(d, "n", "1")); } catch (NumberFormatException ignorado) { }
        if (n > 1) texto = texto + "  (+" + (n - 1) + ")";
        int partida = 0;
        try { partida = Integer.parseInt(valor(d, "partida", "0")); } catch (NumberFormatException ignorado) { }

        Intent abrir = new Intent(this, MainActivity.class)
                .putExtra(MainActivity.EXTRA_IR, valor(d, "url", "#/"))
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        PendingIntent pi = PendingIntent.getActivity(this, partida, abrir,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);

        NotificationCompat.Builder b = new NotificationCompat.Builder(this, CANAL)
                .setSmallIcon(R.drawable.ic_stat_anyone)
                .setColor(ContextCompat.getColor(this, R.color.anyone_acento))
                .setContentTitle(titulo)
                .setContentText(texto)
                .setStyle(new NotificationCompat.BigTextStyle().bigText(texto))
                .setPriority(NotificationCompat.PRIORITY_HIGH)
                .setCategory(NotificationCompat.CATEGORY_MESSAGE)
                .setAutoCancel(true)
                .setContentIntent(pi);
        try {
            nm.notify("partida-" + partida, 1, b.build());
            return true;
        } catch (SecurityException e) {  // sin permiso de notificaciones (Android 13+)
            return false;
        }
    }

    private static String valor(Map<String, String> d, String clave, String porDefecto) {
        String v = d.get(clave);
        return v == null || v.isEmpty() ? porDefecto : v;
    }

    /** POST api/push/recibido {id}: sin sesión, el id es al azar y de un solo uso. */
    private void confirmar(String entrega) {
        try {
            JSONObject cuerpo = new JSONObject().put("id", entrega);
            int codigo = post("api/push/recibido", cuerpo, false);
            if (codigo != 200) Log.w(TAG, "confirmar entrega: HTTP " + codigo);
        } catch (Exception e) {
            Log.w(TAG, "confirmar entrega", e);
        }
    }

    /** Firebase renovó el token: se manda al VPS con la sesión de la web (la cookie de la WebView). */
    @Override
    public void onNewToken(@NonNull String token) {
        if (!activados(this)) return;
        try {
            int codigo = post("api/dispositivos", new JSONObject().put("token", token), true);
            if (codigo != 200) Log.w(TAG, "token nuevo: HTTP " + codigo);
        } catch (Exception e) {
            Log.w(TAG, "token nuevo", e);
        }
    }

    private int post(String ruta, JSONObject cuerpo, boolean conSesion) throws Exception {
        String base = getString(R.string.servidor);
        HttpURLConnection c = (HttpURLConnection) new URL(base + ruta).openConnection();
        try {
            c.setConnectTimeout(10000);
            c.setReadTimeout(10000);
            c.setRequestMethod("POST");
            c.setDoOutput(true);
            c.setRequestProperty("Content-Type", "application/json");
            if (conSesion) {
                String cookie = CookieManager.getInstance().getCookie(base);
                if (cookie == null) return 401;
                c.setRequestProperty("Cookie", cookie);
            }
            try (OutputStream o = c.getOutputStream()) {
                o.write(cuerpo.toString().getBytes(StandardCharsets.UTF_8));
            }
            return c.getResponseCode();
        } finally {
            c.disconnect();
        }
    }
}
