# Eigen systeem uit een pakket op userdata (profiel eigen_systeem.start, soort "dpauto"; DASH01: DASH-PURE).
# Neemt de taak van het eigen /init van het toestel over: USB-kanaal, pakket lezen en controleren, starten.
# Wordt "gesourced" door origineel() en keert niet terug; PID 1 blijft leven, het systeem draait los.
#
# Pakket: blok op PAKKET_OFF met "DPAUTO01\n<lengte>\n<md5>\n", tar.gz vanaf het volgende blok.
# Het pakket bevat /tmp/autostart.sh. Ongeldig of ontbrekend pakket: herstelscherm, de shell blijft bereikbaar
# (zo zet de installer het pakket er de eerste keer op).

stop_invoer
bin_paden
[ -f /dev/graphics/fb0 ] && rm -f /dev/graphics/fb0     # sommige toestellen hebben hier een los bestand
echo 8 > /proc/sys/kernel/printk 2>/dev/null
[ -n "$USB_KANAAL" ] && usb_kanaal

pakket_starten() {
  [ -n "$DEV" ] || DEV=$(zoek_userdata) || { log "own system: no userdata"; return 1; }
  blok=$((PAKKET_OFF / 4096))
  dd if="$DEV" bs=4096 skip=$blok count=1 2>/dev/null | head -n 3 > $T/pakket.kop
  [ "$(sed -n 1p $T/pakket.kop)" = "DPAUTO01" ] || { log "own system: no package at $PAKKET_OFF"; return 1; }
  len=$(sed -n 2p $T/pakket.kop); md5=$(sed -n 3p $T/pakket.kop)
  case "$len" in ''|*[!0-9]*) log "own system: package header invalid"; return 1 ;; esac
  dd if="$DEV" bs=4096 skip=$((blok + 1)) count=$((len / 4096 + 1)) 2>/dev/null | head -c "$len" > $T/auto.tgz
  [ "$(md5sum $T/auto.tgz | cut -d' ' -f1)" = "$md5" ] || { log "own system: package checksum wrong"; return 1; }
  tar -xzf $T/auto.tgz -C "${PAKKET_DOEL:-/}" 2>/dev/null || { log "own system: unpacking failed"; return 1; }
  rm -f $T/auto.tgz
  log "own system: package ok ($len bytes), starting"
  a="${PAKKET_DOEL:-}/tmp/autostart.sh"
  [ -f "$a" ] || { log "own system: no /tmp/autostart.sh in the package"; return 1; }
  # na de start niets meer over het scherm tekenen, ook niet als autostart.sh met een fout eindigt
  sh "$a"; log "own system: autostart.sh finished (rc=$?)"
  return 0
}

if pakket_starten; then
  while :; do sleep 3600; done
fi
log "own system: not started, recovery"
toon herstel
herstel_shell
