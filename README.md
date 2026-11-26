# 📺 tele — Kit de limpieza para tu Android TV

Remodela una **Android TV** (probado pensando en una **Durabrand**) quitando apps
basura y servicios inútiles, y opcionalmente cambiando el launcher por uno ligero.

Todo es **reversible**: antes de tocar nada guarda un respaldo, y puedes deshacer
la limpieza con un solo comando.

---

## ⚠️ Compatibilidad con tu TV (Durabrand)

Datos leídos del televisor:

| Campo | Valor |
|---|---|
| Modelo | `Smart_TV` (firmware genérico) |
| Android | **4.4.2 (KitKat)** |
| Kernel | `3.10.33` (oct 2016) |
| Build | `Smart-TV_1.0.0.1_20161013.181601` |

Consecuencias importantes:

- ❌ **No se pueden instalar launchers modernos** (Projectivy, FLauncher): piden
  Android 6.0+.
- ✅ **Sí se pueden desactivar apps basura** (`pm disable`), que es lo que más
  aligera la TV.
- ⚠️ **Modo agresivo (desinstalar) desactivado por defecto**: en 4.4 no existe
  `cmd package install-existing`, así que desinstalar **no se puede restaurar**
  sin root. El kit cambia solo a modo conservador.
- 🔎 Puede que la TV **no tenga** la opción "Depuración por red". En ese caso hay
  que buscar un menú de fábrica o usar otro método (ver más abajo).

> Para una TV de 2016 con Android 4.4, la mejor solución a largo plazo suele ser
> **conectar un dispositivo externo** (Fire TV Stick, Chromecast, o un TV box) y
> usar la Durabrand solo como pantalla. Aun así, aquí limpiaremos todo lo que se
> pueda.

---

## ✅ Requisitos

- Una **Android TV** con opciones de desarrollador (tu Durabrand lo es).
- La TV y tu PC en **el mismo WiFi**.
- `adb` (platform-tools) y **Python 3** en tu PC. En Ubuntu/Debian:

  ```bash
  sudo apt install adb python3
  ```

- No hace falta instalar nada más: el kit usa solo la librería estándar de Python.

---

## 🚀 Preparar la TV (una sola vez)

1. En la TV entra a **Ajustes → Información** (o "Acerca de").
2. Toca **7 veces** sobre *Número de compilación / Build* hasta que diga
   "Ya eres desarrollador".
3. Vuelve a **Ajustes → Opciones de desarrollador** y activa:
   - **Depuración por red** (*Network debugging* / *ADB debugging*).
4. Anota la **IP** y el **puerto** que aparecen ahí.
   - En Android 11+ hay además "**Emparejar dispositivo**" → te da un **código de 6 dígitos**.

> ⚠️ Algunas TVs baratas usan un puerto distinto a `5555`. Usa el que muestre la pantalla.

---

## 🔌 Conectar

```bash
# Android 11+ (necesita emparejar una vez):
./tele pair 192.168.1.50 37841 123456      # IP, puerto de EMPAREJAR, codigo
./tele connect 192.168.1.50 --port 37845   # IP, puerto de DEPURACION

# Android 9/10 (mas simple):
./tele connect 192.168.1.50
```

Comprueba que quedó conectada:

```bash
./tele devices
./tele info
```

---

## 🧭 Flujo recomendado

```bash
./tele doctor            # 1) revisa el entorno
./tele connect <IP>      # 2) conecta
./tele info              # 3) mira que TV es
./tele scan --all        # 4) ve TODO lo que trae instalado
./tele backup            # 5) respalda el estado original  (IMPORTANTE)
./tele debloat --dry-run # 6) simula la limpieza, no toca nada
./tele debloat           # 7) aplica la limpieza
./tele launcher --github spocky/miproja1   # 8) launcher ligero (Projectivy)
./tele tune              # 9) reduce animaciones (se siente mas rapida)
./tele boost             # 10) libera RAM (repetir tras cada reinicio)
./tele reboot            # 11) reinicia para ver los cambios
```

Si algo no te gusta:

```bash
./tele restore --last    # deshace TODA la ultima limpieza
./tele launcher --revert # vuelve al launcher original
./tele tune --restore    # animaciones normales
```

---

## 🧰 Comandos

| Comando | Qué hace |
|---|---|
| `doctor` | Verifica adb, archivos y dispositivos. |
| `devices` | Lista dispositivos ADB conectados. |
| `connect <ip> [--port N]` | Conecta a la TV por red. |
| `pair <ip> <puerto> <codigo>` | Empareja en Android 11+. |
| `disconnect [ip]` | Desconecta. |
| `info` | Modelo, Android, RAM, almacenamiento. |
| `scan [--all]` | Analiza las apps instaladas por categorías. |
| `backup` | Guarda un JSON con el estado actual. |
| `debloat` | Quita la basura (ver opciones abajo). |
| `restore [--last]` | Deshace la última limpieza. |
| `launcher` | Instala/cambia el launcher. |
| `tune` | Ajusta animaciones para que vaya más fluida. |
| `boost` | Libera RAM deteniendo Google Play Services (repetir tras reiniciar). |
| `reboot` | Reinicia la TV. |
| `report` | Genera un reporte en Markdown. |

### Opciones de `debloat`

| Opción | Descripción |
|---|---|
| `--mode aggressive` | **Desinstala** de verdad (por defecto). Reversible. |
| `--mode conservative` | Solo **desactiva** (más seguro). |
| `--categories ads,google,aosp` | Qué categorías quitar. |
| `--include pkg1,pkg2` | Añade paquetes concretos. |
| `--exclude pkg1` | Excluye paquetes concretos. |
| `--max-risk low\|med\|high` | Limita por nivel de riesgo. |
| `--dry-run` | Simula sin aplicar. |
| `--yes` | No preguntar. |
| `--no-backup` | No respaldar antes (no recomendado). |

Ejemplos:

```bash
# Solo publicidad, lo más seguro:
./tele debloat --categories ads

# Quitar también apps de streaming preinstaladas:
./tele debloat --categories ads,google,aosp,streaming

# Añadir una app basura concreta que viste en el scan:
./tele debloat --include com.fabricante.basura
```

---

## 🖥️ Cambiar el launcher

> ⚠️ **En tu TV (Android 4.4.2) los launchers modernos NO arrancan.** Projectivy
> y FLauncher requieren Android 6.0+. En 4.4 hay que usar uno viejo y liviano.

| Launcher | Paquete | Android mínimo | Notas |
|---|---|---|---|
| **ATV Launcher (free)** | `ca.dstudio.atvlauncher.free` | 4.1 | Mosaicos + reloj y fecha. El más vistoso en 4.4. **Recomendado.** |
| **Simple TV Launcher** | `org.cosinus.launchertv` | 4.0 | Open source, ultraminimalista. |
| Projectivy | `com.spocky.projengmenu` | 6.0 | No arranca en 4.4. |
| FLauncher | `me.efesser.flauncher` | 6.0 | No arranca en 4.4. |

```bash
./tele launcher --apk apks/ATVLauncher-free.apk   # instalar el APK elegido
./tele launcher --apk apks/SimpleTVLauncher-2.0.2.apk
```

> **En Android 4.4 no existe `set-home-activity`.** La forma de fijar el launcher
> por defecto es abrir el selector (tecla **HOME**) y elegir el nuevo + **Siempre**.
> Se hace con el control remoto, o por ADB con navegación D-pad (el toque táctil
> no siempre marca la selección).

```bash
./tele launcher --list                              # ver opciones
./tele launcher --github spocky/miproja1            # instala Projectivy desde GitHub
./tele launcher --apk ~/Descargas/mi-launcher.apk   # desde un APK local
./tele launcher --url https://.../launcher.apk      # desde una URL
./tele launcher --revert                            # volver al launcher original
```

> En algunas TVs la marca de "predeterminado" solo se logra desactivando el
> launcher de stock. El comando intenta primero el método limpio
> (`set-home-activity`) y, si falla, desactiva el de stock. Puedes revertir con
> `--revert`.

---

## ⚡ Boost de RAM (`tele boost`)

En Android 4.4, **Google Play Services** (`com.google.android.gms`) no se puede
bloquear ni desactivar (la TV lo rechaza desde shell, sin root), pero consume
~150 MB. La única forma de liberarlo es detenerlo:

```bash
./tele boost        # detiene gms y re-bloquea gsf/Store
```

- Libera entre **40 y 120 MB** de RAM al instante (medido: 39 → 155 MB).
- **gms vuelve a arrancar solo cuando reiniciás la TV**: corré `./tele boost` de nuevo.
- `--package X` para detener otra app; `--no-reblock` para no tocar gsf/Store.

---

## ▶️ SmartTube: que los videos carguen rápido (códec H.264)

**Síntoma:** cada video tarda ~30 s en empezar a reproducirse.

**Causa:** YouTube sirve **VP9** por defecto, y el chip de esta TV
(Amlogic **meson8 / S805**) **no decodifica VP9 por hardware** — solo tiene
hardware para **H.264 (`video/avc`)** y HEVC. Al reproducir VP9, lo hace por
software (lentísimo).

**Solución (dentro de SmartTube, con el control):**

1. Menú lateral derecho → **Configuración**.
2. **Configuración del reproductor** → **Ajustes preestablecidos de vídeo**.
3. Elegir un preset que termine en **`avc`**, por ejemplo **`720p 30fps avc`**
   (la pantalla es 720p nativa → mejor calidad + hardware).
4. (Opcional) **Búfer de video → Alto**, para que arranque más parejo.

> Los presets ya traen el códec en el nombre (`avc` = H.264 por hardware).
> Con "Deshabilitada" SmartTube elige solo (VP9 → lento).

**Cómo verificar por ADB** que quedó en hardware (logcat):

```bash
adb -s <IP>:5555 logcat -c
# reproducir un video y luego:
adb -s <IP>:5555 logcat -d | grep -iE 'video/avc|OMX.amlogic.avc|vp9'
# debe aparecer: video/avc ... OMX.amlogic.avc.decoder.awesome
# y NO debe aparecer: vp9
```

Resultado medido: el video pasó de ~30 s a **< 2 s** en arrancar, con el
decodificador de hardware `OMX.amlogic.avc.decoder.awesome`.

---

## 📺 Streaming gratis y legal en Android 4.4 (¿alternativa a Pluto TV?)

Probé, **una por una**, las apps de streaming gratis y legales que existen
(instaladas y ejecutadas en esta TV). Resultado real:

| App | Paquete | Android mín. | ¿Instala? | ¿Funciona? |
|---|---|---|---|---|
| **SmartTube** (YouTube sin anuncios) | `org.smarttube.stable` | 4.2 | ✅ | ✅ |
| **VLC 3.0.x** (build **armeabi-v7a** de F-Droid) | `org.videolan.vlc` | 2.3 | ✅ | ✅ reproduce red por hardware |
| **IPTV Playlist** | `com.iptvbin` | 4.2 | ✅ | ✅ (reproductor de listas M3U) |
| Kodi 16.1 "Jarvis" | `org.xbmc.kodi` | 4.2 | ✅ | ❌ **crashea** al iniciar vídeo (`Exception caught on main loop`; EGL/Mali-450) |
| XUMO 1.1 | `com.xumo.xumo.tv` | 4.4 | ✅ | ❌ **crashea** (`NullPointerException` en `android.widget.Switch`, bug de 4.4) |
| Pluto TV 3.9.0 | `tv.pluto.android` | 4.4 | ✅ | ❌ el servidor rechaza la app vieja |
| Cont.ar 3.2.1 | `com.cont.ar` | 4.4 | ✅ | ❌ el servicio cerró (`api.cont.ar` ya no existe) |
| CINE.AR Play 1.8.2 | `com.arsat.odeon.mobile` | 5.0 | ❌ | — |
| Samsung TV Plus | `com.samsung.android.tvplus` | 9.0 | ❌ | — |
| Amazon Freevee | `com.amazon.imdb.tv.mobile.app` | 5.0 | ❌ | — |
| STIRR | `com.sbgtv.stirr` | 5.0 | ❌ | — |

> **La TV sí reproduce video por HTTPS moderno.** Se verificó VLC abriendo un
> stream HLS por TLS 1.2 (Fastly) y decodificando con el hardware
> (`AmlogicVideoDecoderAwesome`). El problema **no es la red**: es que los
> servicios modernos ya no soportan Android 4.4 y sus apps viejas fueron
> retiradas, o crashean en este framework.

**Conclusión:** hoy no existe una app "tipo Pluto TV" que funcione en esta TV.
Las opciones que **sí** andan:

1. **Pluto TV por Chromecast** (la mejor): instalá Pluto TV en el celular o la PC
   y transmití a la TV. Catálogo y calidad completos, gratis y legal.
2. **VLC** + una lista **M3U legal** de canales públicos/abiertos (VLC reproduce
   HLS/M3U8 por red, con hardware). También sirve para `Red local` y USB.
3. **IPTV Playlist** si preferís una app con interfaz de canales.
4. **SmartTube** para YouTube (ver sección de arriba).

```bash
# Instalar los que SÍ funcionan (APKs en apks/):
adb -s <IP>:5555 install -r apks/VLC-3.0.13-armeabi-v7a-fdroid.apk
adb -s <IP>:5555 install -r apks/IPTVPlaylist-1.9.apk
```

> ⚠️ **Ojo con el VLC de Aptoide**: sirve solo el build **armeabi-v7a** (el de
> F-Droid). Los APK de Aptoide venían en **x86_64** y crashean con
> `UnsatisfiedLinkError: vlcjni`.

---

## 🛟 Seguridad y recuperación

- **Nada se borra de la partición del sistema.** `debloat` usa
  `pm uninstall --user 0`, que solo quita el paquete **para tu usuario**. El APK
  sigue en el sistema y se recupera con `restore`.
- Los paquetes de `protected.txt` **nunca** se tocan.
- Cada `debloat` crea un archivo `session-*.json` en `backups/` con todo lo que hizo.
- Si la TV quedara rara: `./tele restore --last` y `./tele reboot`.
- **Peor caso** (si desactivaste un launcher y no ves nada): puedes recuperar la
  TV por ADB igualmente, porque `restore` no necesita la pantalla.

---

## 📂 Estructura

```
tele/
├── tele              # lanzador corto (./tele ...)
├── tele.py           # programa principal
├── bloatlist.txt     # qué se considera basura
├── protected.txt     # qué NUNCA se toca
├── backups/          # respaldos y sesiones (se crea solo)
├── logs/             # registro de actividad
├── apks/             # APKs descargados
├── tools/            # utilidades (minsdk.py, streaming-test.sh)
├── shots/            # capturas y volcados de pantalla de pruebas
└── README.md
```

---

## ❓ Problemas comunes

| Síntoma | Solución |
|---|---|
| `unable to connect` | ¿Misma WiFi? ¿Depuración por red activada? Prueba el puerto exacto que muestra la TV. |
| `unauthorized` | Mira la TV: debe salir un aviso "¿Permitir depuración?" → Acepta. |
| Android 11+ pide código | Usa `tele pair <ip> <puerto> <codigo>` antes de `connect`. |
| No aparece el launcher nuevo | Reinicia con `tele reboot`. Si sigue, prueba `--force`. |
| Se ve todo raro tras limpiar | `./tele restore --last` y `./tele reboot`. |
| YouTube tarda ~30 s en cargar cada video | Forzar códec **H.264** en SmartTube (ver sección ▶️ SmartTube más arriba). |
| No encuentro app de streaming "tipo Pluto TV" | En Android 4.4 no existe. Usá **Pluto TV por Chromecast**, o **VLC/IPTV Playlist** (ver sección 📺 Streaming). |

---

## ⚖️ Nota

Usa esto **bajo tu responsabilidad** en un equipo que sea tuyo. El kit está
diseñado para ser conservador y reversible, pero cada TV es distinta: revisa
siempre con `--dry-run` antes de aplicar.
