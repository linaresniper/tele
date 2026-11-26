#!/usr/bin/env bash
# Espera a que la tele vuelva a la red, instala Kodi 16.1 y XUMO 1.1 y prueba que abran.
set -u
cd "$(dirname "$0")/.."
D=192.168.0.17
LOG=logs/streaming-test.log
mkdir -p logs shots
: > "$LOG"
log(){ echo "[$(date +%H:%M:%S)] $*" | tee -a "$LOG"; }

log "esperando tele $D ..."
ok=0
for i in $(seq 1 360); do
  if ping -c1 -W2 $D >/dev/null 2>&1; then ok=1; log "ping OK (intento $i)"; break; fi
  sleep 5
done
[ "$ok" = 1 ] || { log "tele nunca volvio"; exit 1; }

adb connect $D:5555 >>"$LOG" 2>&1
sleep 3
log "sdk=$(adb -s $D:5555 shell getprop ro.build.version.sdk 2>/dev/null | tr -d '\r')"

log "== instalo Kodi 16.1 =="
adb -s $D:5555 install -r apks/Kodi-16.1-Jarvis.apk 2>&1 | tr -d '\r' | tail -2 | tee -a "$LOG"
log "== instalo XUMO 1.1 =="
adb -s $D:5555 install -r apks/Xumo-1.1.apk 2>&1 | tr -d '\r' | tail -2 | tee -a "$LOG"
adb -s $D:5555 shell "pm list packages | grep -E 'xbmc|xumo'" 2>&1 | tr -d '\r' | tee -a "$LOG"

log "== abro Kodi =="
adb -s $D:5555 logcat -c 2>/dev/null
adb -s $D:5555 shell "monkey -p org.xbmc.kodi -c android.intent.category.LAUNCHER 1" >/dev/null 2>&1
sleep 25
adb -s $D:5555 shell "dumpsys window windows | grep mCurrentFocus" 2>&1 | tr -d '\r' | tee -a "$LOG"
adb -s $D:5555 shell "uiautomator dump /sdcard/kodi.xml >/dev/null 2>&1; cat /sdcard/kodi.xml" 2>&1 | tr -d '\r' > shots/kodi.xml
grep -oE '(text|content-desc)="[^"]+"' shots/kodi.xml 2>/dev/null | sort -u | head -30 | tee -a "$LOG"
adb -s $D:5555 shell "screencap -p /sdcard/kodi.png" 2>/dev/null
adb -s $D:5555 pull /sdcard/kodi.png shots/kodi.png 2>&1 | tail -1 | tee -a "$LOG"

log "== abro XUMO =="
adb -s $D:5555 shell "am force-stop org.xbmc.kodi" >/dev/null 2>&1
adb -s $D:5555 logcat -c 2>/dev/null
adb -s $D:5555 shell "monkey -p com.xumo.xumo.tv -c android.intent.category.LAUNCHER 1" >/dev/null 2>&1
sleep 20
adb -s $D:5555 shell "dumpsys window windows | grep mCurrentFocus" 2>&1 | tr -d '\r' | tee -a "$LOG"
adb -s $D:5555 shell "uiautomator dump /sdcard/xumo.xml >/dev/null 2>&1; cat /sdcard/xumo.xml" 2>&1 | tr -d '\r' > shots/xumo.xml
grep -oE '(text|content-desc)="[^"]+"' shots/xumo.xml 2>/dev/null | sort -u | head -30 | tee -a "$LOG"
log "== log errores red =="
adb -s $D:5555 logcat -d 2>/dev/null | grep -iE "xumo|tls|ssl|handshake|UnknownHost|ConnectException|refused|403|404" | tail -20 | tr -d '\r' | tee -a "$LOG"
log "== listo =="
