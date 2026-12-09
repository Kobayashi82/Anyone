package net.kobayashi82.anyone;

import android.Manifest;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.webkit.WebView;
import androidx.activity.EdgeToEdge;
import androidx.activity.OnBackPressedCallback;
import androidx.core.app.NotificationManagerCompat;
import com.getcapacitor.BridgeActivity;
import com.getcapacitor.JSObject;
import com.getcapacitor.PermissionState;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import com.getcapacitor.annotation.Permission;
import com.getcapacitor.annotation.PermissionCallback;
import com.google.firebase.messaging.FirebaseMessaging;

/**
 * Anyone? para Android: la web del VPS (capacitor.config.json, server.url) con avisos por FCM.
 * Lo nativo es poco: este plugin («Anyone», la web lo llama con Capacitor.nativePromise) y AvisosService.
 */
public class MainActivity extends BridgeActivity {

    /** Al tocar un aviso: «#/p/<id>» (el extra lo pone AvisosService). */
    static final String EXTRA_IR = "ir";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        registerPlugin(AnyonePlugin.class);
        super.onCreate(savedInstanceState);
        EdgeToEdge.enable(this);
        AvisosService.crearCanal(this);
        ir(getIntent());

        // -- Atrás: lo de la web (la página navega con #/…). Sin historial (se entró por un aviso), a la lista;
        // -- en la lista, la app se va al fondo.
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                WebView w = getBridge().getWebView();
                String url = w.getUrl() == null ? "" : w.getUrl();
                int i = url.indexOf('#');
                String hash = i < 0 ? "" : url.substring(i);
                if (w.canGoBack()) w.goBack();
                else if (!hash.isEmpty() && !hash.equals("#/") && url.startsWith(getString(R.string.servidor)))
                    w.evaluateJavascript("location.replace('#/')", null);
                else moveTaskToBack(true);
            }
        });
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        ir(intent);
    }

    /** Abre en la web la partida del aviso que se ha tocado. */
    private void ir(Intent intent) {
        String destino = intent == null ? null : intent.getStringExtra(EXTRA_IR);
        if (destino == null || !destino.matches("#/[A-Za-z0-9/_-]*")) return;
        intent.removeExtra(EXTRA_IR);
        String url = getString(R.string.servidor) + destino;
        WebView w = getBridge().getWebView();
        w.post(() -> w.loadUrl(url));
    }

    /** Los avisos, desde la web: estado(), activar() → {token}, desactivar(), abrirAjustes(). */
    @CapacitorPlugin(name = "Anyone", permissions = {
            @Permission(alias = "avisos", strings = {Manifest.permission.POST_NOTIFICATIONS})})
    public static class AnyonePlugin extends Plugin {

        private boolean pidePermiso() {
            return Build.VERSION.SDK_INT >= 33;  // antes de Android 13 las notificaciones no piden permiso
        }

        private String permiso() {
            if (!NotificationManagerCompat.from(getContext()).areNotificationsEnabled()) {
                return pidePermiso() && getPermissionState("avisos") != PermissionState.DENIED ? "prompt" : "denied";
            }
            return "granted";
        }

        @PluginMethod
        public void estado(PluginCall call) {
            JSObject r = new JSObject();
            r.put("permiso", permiso());
            r.put("activados", AvisosService.activados(getContext()));
            try {
                r.put("version", getContext().getPackageManager()
                        .getPackageInfo(getContext().getPackageName(), 0).versionName);
            } catch (Exception ignorado) { }
            call.resolve(r);
        }

        @PluginMethod
        public void activar(PluginCall call) {
            if (pidePermiso() && getPermissionState("avisos") != PermissionState.GRANTED) {
                requestPermissionForAlias("avisos", call, "trasPermiso");
                return;
            }
            pedirToken(call);
        }

        @PermissionCallback
        private void trasPermiso(PluginCall call) {
            if (getPermissionState("avisos") != PermissionState.GRANTED) {
                call.reject("permiso", "denegado");
                return;
            }
            pedirToken(call);
        }

        private void pedirToken(PluginCall call) {
            FirebaseMessaging.getInstance().getToken().addOnCompleteListener(t -> {
                if (!t.isSuccessful() || t.getResult() == null) {
                    call.reject("No se pudo conseguir el token de Firebase", t.getException());
                    return;
                }
                AvisosService.marcarActivados(getContext(), true);
                JSObject r = new JSObject();
                r.put("token", t.getResult());
                r.put("permiso", permiso());
                call.resolve(r);
            });
        }

        @PluginMethod
        public void desactivar(PluginCall call) {
            AvisosService.marcarActivados(getContext(), false);
            FirebaseMessaging.getInstance().deleteToken().addOnCompleteListener(t -> call.resolve());
        }

        // --- actualizaciones (Actualizador) ---------------------------------------------------------------

        /** La versión instalada y la publicada: {actual, codigo, version, hay, tamano}. */
        @PluginMethod
        public void buscarActualizacion(PluginCall call) {
            new Thread(() -> {
                JSObject r = new JSObject();
                long codigo = Actualizador.codigoActual(getContext());
                r.put("actual", Actualizador.versionActual(getContext()));
                r.put("codigo", codigo);
                try {
                    org.json.JSONObject v = Actualizador.publicada(getContext());
                    r.put("version", v.optString("version"));
                    r.put("tamano", v.optLong("size"));
                    r.put("hay", v.optLong("code") > codigo);
                    call.resolve(r);
                } catch (Exception e) {
                    call.reject("No se pudo consultar la versión publicada: " + e.getMessage());
                }
            }).start();
        }

        /**
         * Descarga e instala la versión publicada. Sin permiso para instalar apps, abre esa pantalla de Android y
         * devuelve {permiso: false}. El progreso y el final llegan como evento «actualizacion»:
         * {estado: descargando|instalando|hecho|cancelado|error, progreso, error}.
         */
        @PluginMethod
        public void actualizar(PluginCall call) {
            if (!Actualizador.puedeInstalar(getContext())) {
                getContext().startActivity(Actualizador.permiso(getContext()));
                JSObject r = new JSObject();
                r.put("permiso", false);
                call.resolve(r);
                return;
            }
            long tamano = call.getLong("tamano", 0L);
            Actualizador.alAcabar = (ok, error) -> {
                JSObject e = new JSObject();
                e.put("estado", ok ? "hecho" : error == null ? "cancelado" : "error");
                if (error != null) e.put("error", error);
                notifyListeners("actualizacion", e);
            };
            JSObject r = new JSObject();
            r.put("permiso", true);
            call.resolve(r);
            new Thread(() -> {
                try {
                    Actualizador.instalar(getContext(), tamano, hecho -> {
                        JSObject e = new JSObject();
                        e.put("estado", "descargando");
                        e.put("progreso", hecho);
                        notifyListeners("actualizacion", e);
                    });
                    JSObject e = new JSObject();
                    e.put("estado", "instalando");
                    notifyListeners("actualizacion", e);
                } catch (Exception ex) {
                    JSObject e = new JSObject();
                    e.put("estado", "error");
                    e.put("error", "No se pudo descargar la actualización (" + ex.getMessage() + ")");
                    notifyListeners("actualizacion", e);
                }
            }).start();
        }

        /** La ficha de la app en los ajustes de Android (MIUI: inicio automático y batería). */
        @PluginMethod
        public void abrirAjustes(PluginCall call) {
            Intent intent = new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                    Uri.fromParts("package", getContext().getPackageName(), null));
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            getContext().startActivity(intent);
            call.resolve();
        }
    }
}
