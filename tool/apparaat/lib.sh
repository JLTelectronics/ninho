T=${NINHO_TMP:-/tmp}
log() { echo "ninho: $*" > /dev/kmsg 2>/dev/null || echo "ninho: $*" >&2; }

waakhond() {
  [ -f $T/waakhond ] && return 0
  for w in /dev/watchdog /dev/watchdog0; do
    [ -c "$w" ] || continue
    mkfifo $T/waakhond.klok 2>/dev/null
    (
      exec 4>"$w" 5<>$T/waakhond.klok || exit 1
      while :; do printf '1' >&4; read -t 2 x <&5; done
    ) &
    echo $! >> $T/achtergrond
    echo "$w" > $T/waakhond
    log "watchdog: $w kept alive"
    return 0
  done
  return 1
}

scherm_aan() {
  for b in /sys/class/backlight/*/brightness /sys/class/leds/lcd-backlight/brightness; do
    [ -e "$b" ] || continue
    m=$(cat "${b%/*}/max_brightness" 2>/dev/null)
    echo "${m:-255}" > "$b" 2>/dev/null
  done
  echo 0 > /sys/class/graphics/fb0/blank 2>/dev/null
  g=/sys/class/graphics/fb0
  [ -e $g ] && log "screen: $(cat $g/virtual_size 2>/dev/null) $(cat $g/bits_per_pixel 2>/dev/null)bpp stride=$(cat $g/stride 2>/dev/null) mode=$(head -n 1 $g/modes 2>/dev/null) name=$(cat $g/name 2>/dev/null)"
}

vind_partitie() {
  for u in /sys/class/block/*/uevent; do
    grep -qx "PARTNAME=$1" "$u" 2>/dev/null || continue
    d=$(sed -n 's/^DEVNAME=//p' "$u")
    if [ ! -b "/dev/$d" ]; then
      ma=$(sed -n 's/^MAJOR=//p' "$u"); mi=$(sed -n 's/^MINOR=//p' "$u")
      mknod "/dev/$d" b "$ma" "$mi" 2>/dev/null
    fi
    echo "/dev/$d"
    return 0
  done
  return 1
}

mod_n() { b=${1##*/}; b=${b%.ko}; echo "$b" | tr - _; }

mod_bereid() {
  M=${MODULES_MAP:-/lib/modules}
  rm -f $T/m.pad $T/m.dep $T/m.pre $T/m.post $T/m.opt $T/m.blok $T/m.klaar $T/m.ok
  touch $T/m.pad $T/m.dep $T/m.pre $T/m.post $T/m.opt $T/m.blok $T/m.klaar $T/m.ok
  lijst=""
  for f in dep softdep options blocklist; do [ -f "$M/modules.$f" ] && lijst="$lijst $M/modules.$f"; done
  [ -n "$lijst" ] && awk -v T="$T" '
    function n(s) { sub(/.*\//, "", s); sub(/\.ko$/, "", s); gsub(/-/, "_", s); return s }
    FILENAME ~ /modules\.dep$/ {
      split($0, a, ":"); k = n(a[1]); print k, a[1] > (T "/m.pad")
      m = split(a[2], d, " "); s = k; for (i = m; i >= 1; i--) s = s " " n(d[i]); print s > (T "/m.dep"); next }
    FILENAME ~ /modules\.softdep$/ && $1 == "softdep" {
      k = n($2); modus = ""; pre = k; post = k
      for (i = 3; i <= NF; i++) {
        if ($i == "pre:") { modus = "pre"; continue }
        if ($i == "post:") { modus = "post"; continue }
        if (modus == "pre") pre = pre " " n($i); else if (modus == "post") post = post " " n($i)
      }
      print pre > (T "/m.pre"); print post > (T "/m.post"); next }
    FILENAME ~ /modules\.options$/ && $1 == "options" {
      k = n($2); $1 = ""; $2 = ""; sub(/^ +/, ""); print k, $0 > (T "/m.opt"); next }
    FILENAME ~ /modules\.blocklist$/ && $1 == "blocklist" { print n($2) > (T "/m.blok"); next }
  ' $lijst
  for f in "$M"/*.ko; do [ -f "$f" ] && echo "$(mod_n "$f") ${f##*/}"; done >> $T/m.pad
  for tok in $(cat "${CMDLINE:-/proc/cmdline}" 2>/dev/null); do
    case "$tok" in
      *=*) k=${tok%%=*}; case "$k" in *.*) echo "$(echo "${k%%.*}" | tr - _) ${k#*.}=${tok#*=}" >> $T/m.opt ;; esac ;;
    esac
  done
}

mod_laad() {
  local k d p opties diep
  k=$1; diep=${2:-0}
  grep -qx "$k" $T/m.klaar && return 0
  echo "$k" >> $T/m.klaar
  [ "$diep" -lt 30 ] || return 1
  for d in $(sed -n "s/^$k //p" $T/m.pre); do mod_laad "$d" $((diep + 1)); done
  for d in $(sed -n "s/^$k //p" $T/m.dep); do mod_laad "$d" $((diep + 1)); done
  p=$(sed -n "s/^$k //p" $T/m.pad | head -n 1)
  if [ -n "$p" ]; then
    [ -f "$M/$p" ] || p=${p##*/}
    opties=$(sed -n "s/^$k //p" $T/m.opt | tr '\n' ' ')
    if insmod "$M/$p" $opties 2>/dev/null; then
      [ -n "$opties" ] && log "module: $k $opties"
      echo "$k" >> $T/m.ok
    fi
  fi
  for d in $(sed -n "s/^$k //p" $T/m.post); do mod_laad "$d" $((diep + 1)); done
}

laad_modules() {
  [ -f "${MODULES_MAP:-/lib/modules}/modules.load" ] || return 0
  [ -f $T/modules-geladen ] && return 0
  touch $T/modules-geladen
  if [ -n "$USB_VASTHOUDEN" ]; then
    for o in /sys/bus/platform/devices/*.usb/driver_override; do
      [ -e "$o" ] && echo none > "$o" 2>/dev/null && log "usb: controller ${o%/*} held back (profile)"
    done
  fi
  mod_bereid
  while read -r m; do
    [ -n "$m" ] || continue
    k=$(mod_n "$m")
    grep -qx "$k" $T/m.blok && { log "module: $k skipped (blocklist)"; continue; }
    mod_laad "$k"
  done < "$M/modules.load"
  log "modules: $(wc -l < $T/m.ok 2>/dev/null || echo 0) loaded (libmodprobe order)"
  mdev -s 2>/dev/null
}

zoek_userdata() {
  n=0
  while [ $n -lt ${OPSLAG_WACHT:-10} ]; do
    d=$(vind_partitie userdata) && { echo "$d"; return 0; }
    [ $n = 1 ] && laad_modules
    mdev -s 2>/dev/null
    sleep 1
    n=$((n + 1))
  done
  return 1
}

u32() { dd if="$1" bs=1 skip="$2" count=4 2>/dev/null | od -An -tu4 | tr -d ' \n'; }

actieve_slot() {
  s=$(sed -n 's/.*androidboot.slot_suffix=\(_[ab]\).*/\1/p' /proc/cmdline 2>/dev/null)
  [ -z "$s" ] && s=$(sed -n 's/^androidboot.slot_suffix *= *"\(_[ab]\)".*/\1/p' /proc/bootconfig 2>/dev/null)
  echo "${s:-_a}"
}

lp_vind() {
  sup=$1; naam=$2
  [ "$(u32 "$sup" 4096)" = 1634485351 ] || return 1
  h=12288
  [ "$(u32 "$sup" $h)" = 1095520304 ] || return 1
  hs=$(u32 "$sup" $((h + 8)))
  p_off=$(u32 "$sup" $((h + 80))); p_n=$(u32 "$sup" $((h + 84))); p_sz=$(u32 "$sup" $((h + 88)))
  e_off=$(u32 "$sup" $((h + 92))); e_sz=$(u32 "$sup" $((h + 100)))
  t=$((h + hs))
  i=0
  while [ $i -lt "$p_n" ]; do
    b=$((t + p_off + i * p_sz))
    n=$(dd if="$sup" bs=1 skip=$b count=36 2>/dev/null | tr -d '\000')
    if [ "$n" = "$naam" ]; then
      eerste=$(u32 "$sup" $((b + 40))); aantal=$(u32 "$sup" $((b + 44)))
      [ "$aantal" = 1 ] || return 1
      e=$((t + e_off + eerste * e_sz))
      [ "$(u32 "$sup" $((e + 8)))" = 0 ] && [ "$(u32 "$sup" $((e + 20)))" = 0 ] || return 1
      lo=$(u32 "$sup" $((e + 12))); hi=$(u32 "$sup" $((e + 16)))
      echo $(( (hi * 4294967296 + lo) * 512 ))
      return 0
    fi
    i=$((i + 1))
  done
  return 1
}

# De Ninho-schijf staat op userdata op SCHIJF_OFF (bytes, uit het profiel; standaard 0). De posities in
# de kop zijn relatief aan het begin van de schijf; hier worden ze absoluut binnen userdata.
lees_kop() {
  o=${SCHIJF_OFF:-0}
  dd if="$1" bs=4096 skip=$((o / 4096)) count=1 2>/dev/null | tr -d '\000' > $T/kop
  [ "$(head -n 1 $T/kop)" = "NINHO1" ] || return 1
  grep -E '^[A-Z][A-Z0-9_]*=[A-Za-z0-9_./-]*$' $T/kop | grep -v '^SCHIJF_OFF=' > $T/kop.sh
  . $T/kop.sh
  for k in ANDROID_OFF LINUX_OFF DATA_OFF; do
    eval "v=\$$k"
    [ -n "$v" ] && eval "$k=$((v + o))"
  done
  [ "$o" = 0 ] || log "disk: Ninho disk at $((o >> 20)) MB on userdata"
  return 0
}

stop_invoer() {
  [ -f $T/lezers ] || return 0
  kill $(cat $T/lezers) 2>/dev/null
  killall dd od 2>/dev/null
  rm -f $T/lezers
  exec 3<&- 2>/dev/null
}

stop_achtergrond() {
  [ -f $T/achtergrond ] && kill $(cat $T/achtergrond) 2>/dev/null
  rm -f $T/achtergrond
}

origineel() {
  # eigen systeem uit een pakket op userdata (profiel eigen_systeem.start, DASH01: DASH-PURE)
  [ -n "$PAKKET_OFF" ] && . /ninho/eigen.sh
  stop_achtergrond
  [ -e /init.stock ] || { log "no /init.stock"; herstel_shell; }
  cd /
  umount -l /tmp /dev /sys /proc 2>/dev/null
  exec /init.stock "$@"
}

FB=/dev/fb0
fb_klaar() {
  [ -e $FB ] || FB=/dev/graphics/fb0
  [ -e $FB ] || return 1
  bpp=$(cat /sys/class/graphics/fb0/bits_per_pixel 2>/dev/null)
  [ -z "$bpp" ] || [ "$bpp" = "$SCHERM_BPP" ] || { log "fb has ${bpp}bpp, expected $SCHERM_BPP"; return 1; }
  vs=$(cat /sys/class/graphics/fb0/virtual_size 2>/dev/null)
  [ -z "$vs" ] || [ "${vs%%,*}" = "$SCHERM_W" ] || { log "fb is ${vs%%,*} wide, profile says $SCHERM_W: no picture"; return 1; }
  return 0
}

toon() {
  f=/ninho/scherm/$1.gz
  [ -e "$f" ] && fb_klaar || return 0
  echo 0,0 > /sys/class/graphics/fb0/pan 2>/dev/null
  rij=$((SCHERM_W * SCHERM_BPP / 8))
  s=$(cat /sys/class/graphics/fb0/stride 2>/dev/null)
  if [ -z "$s" ] || [ "$s" = "$rij" ]; then
    zcat "$f" > $FB 2>/dev/null
  else
    zcat "$f" > $T/beeld
    y=0
    while [ $y -lt $SCHERM_H ]; do
      { dd if=$T/beeld bs=$rij skip=$y count=1 2>/dev/null; dd if=/dev/zero bs=$((s - rij)) count=1 2>/dev/null; } |
        dd of=$FB bs=$s seek=$y count=1 conv=notrunc iflag=fullblock 2>/dev/null
      y=$((y + 1))
    done
    rm -f $T/beeld
  fi
}

invoer_lezer() {
  exec 4<"$1"
  while :; do
    r=$(dd bs=24 count=1 <&4 2>/dev/null | od -An -tu2 -v -w24)
    if [ -z "$r" ]; then
      [ -n "$INVOER_EENMALIG" ] && return
      sleep 1
      continue
    fi
    set -- $r
    [ $# -ge 11 ] && echo "$9 ${10} ${11}"
  done
}

invoer_start() {
  [ -p $T/invoer ] && { invoer_nieuw; return; }
  mkfifo $T/invoer
  exec 3<>$T/invoer
  : > $T/gelezen
  invoer_nieuw
}

# Start lezers voor invoerapparaten die er nog niet waren. Sommige drivers (touch op de DASH01)
# melden zich pas seconden later aan; zonder devtmpfs maken we de node zelf uit /sys.
invoer_nieuw() {
  [ -f $T/gelezen ] || return 0
  if [ -z "$INVOER_APPARATEN" ]; then
    for s in /sys/class/input/event*; do
      [ -e "$s/dev" ] || continue
      e=/dev/input/${s##*/}
      [ -e "$e" ] && continue
      mkdir -p /dev/input
      IFS=: read -r ma mi < "$s/dev" && mknod "$e" c "$ma" "$mi" 2>/dev/null
    done
  fi
  for e in ${INVOER_APPARATEN:-/dev/input/event*}; do
    [ -e "$e" ] || continue
    grep -qx "$e" $T/gelezen && continue
    echo "$e" >> $T/gelezen
    invoer_lezer "$e" > $T/invoer &
    echo $! >> $T/achtergrond
    echo $! >> $T/lezers
    log "input: reader for $e ($(cat /sys/class/input/${e##*/}/device/name 2>/dev/null))"
  done
}

wacht_op_toets() {
  invoer_start
  t=0
  while [ $t -lt "$1" ]; do
    if read -t 1 -u 3 typ code waarde; then
      [ "$typ" = 1 ] && [ "$waarde" = 1 ] && return 0
    else
      t=$((t + 1))
      invoer_nieuw
    fi
  done
  return 1
}

touch_optie() {
  y=$(( $1 * SCHERM_H / ${TOUCH_MAX_Y:-$SCHERM_H} ))
  n=0
  for o in $OPTIES; do
    eval "vak=\$VAK_$n"
    set -- $vak
    [ "$y" -ge "$1" ] && [ "$y" -lt "$2" ] && { echo $n; return; }
    n=$((n + 1))
  done
  echo -1
}

menu_kiezen() {
  invoer_start
  set -- $OPTIES
  N=$#
  i=0; n=0
  for o in $OPTIES; do [ "$o" = "$STANDAARD" ] && i=$n; n=$((n + 1)); done
  toon "menu_$i"
  log "menu ready: $OPTIES (default $STANDAARD, ${TIMEOUT:-8}s)"
  over=${TIMEOUT:-8}; aan=1; ty=0; druk=0
  while :; do
    if read -t 1 -u 3 typ code waarde; then
      aan=0
      [ "$typ" = 0 ] || log "input: type=$typ code=$code value=$waarde"
      case "$typ:$code:$waarde" in
        1:114:1|1:114:2|1:108:1|1:108:2) i=$(( (i + 1) % N )); toon "menu_$i" ;;
        1:115:1|1:115:2|1:103:1|1:103:2) i=$(( (i + N - 1) % N )); toon "menu_$i" ;;
        1:116:1|1:28:1) break ;;
        3:54:*|3:1:*) ty=$waarde ;;
        1:330:1) druk=1 ;;
        1:330:0)
          # alleen een tik die in het menu begon (niet het loslaten van de tik die het menu opende)
          [ $druk = 1 ] || continue
          druk=0
          k=$(touch_optie "$ty")
          [ "$k" -ge 0 ] && { i=$k; toon "menu_$i"; break; } ;;
      esac
    else
      invoer_nieuw
      [ $aan = 1 ] || continue
      over=$((over - 1))
      [ $over -le 0 ] && break
    fi
  done
  n=0
  for o in $OPTIES; do [ $n = $i ] && KEUZE=$o; n=$((n + 1)); done
}

usb_netwerk() {
  G=/sys/kernel/config/usb_gadget/ninho
  mkdir -p /sys/kernel/config 2>/dev/null
  mount -t configfs none /sys/kernel/config 2>/dev/null
  [ -d /sys/kernel/config/usb_gadget ] || { log "usb: no USB gadget support"; return 1; }
  [ -n "$(ls /sys/class/udc 2>/dev/null)" ] || { log "usb: no USB port in device mode (UDC)"; return 1; }
  mkdir -p $G/strings/0x409 $G/configs/c.1/strings/0x409 $G/functions/ecm.0 2>/dev/null || return 1
  echo 0x1d6b > $G/idVendor; echo 0x0104 > $G/idProduct
  echo Ninho > $G/strings/0x409/manufacturer; echo "$1" > $G/strings/0x409/product
  echo ecm > $G/configs/c.1/strings/0x409/configuration
  echo "${USB_MAC_TOESTEL:-02:4e:49:4e:48:01}" > $G/functions/ecm.0/dev_addr 2>/dev/null
  echo "${USB_MAC_COMPUTER:-02:4e:49:4e:48:02}" > $G/functions/ecm.0/host_addr 2>/dev/null
  ln -s $G/functions/ecm.0 $G/configs/c.1/ 2>/dev/null
  ls /sys/class/udc | head -n 1 > $G/UDC 2>/dev/null
  for rs in /sys/class/usb_role/*/role; do echo device > "$rs" 2>/dev/null; done
  sleep 2
  ifconfig usb0 10.0.0.1 netmask 255.255.255.0 up 2>/dev/null
  log "usb: network ready on 10.0.0.1 ($1)"
}

# USB-kanaal van het eigen systeem (profiel eigen_systeem.start.usb_kanaal): dezelfde gadget, MAC's en shell-
# poort als het eigen /init had, zodat de gereedschappen van het toestel (installer, scripts) blijven werken.
# Shell op 2323 (nc) en telnet op 23, alleen via USB bereikbaar zolang het eigen systeem dat zelf zo regelt.
usb_kanaal() {
  [ -f $T/usb_kanaal ] && return 0
  mkdir -p /config
  grep -q " /config " /proc/mounts || mount -t configfs none /config 2>/dev/null
  G=/config/usb_gadget/g1
  [ -d /config/usb_gadget ] || { log "usb: no USB gadget support"; return 1; }
  mkdir -p $G/strings/0x409 $G/configs/c.1/strings/0x409 $G/functions/ecm.0 2>/dev/null
  echo "$USB_VID" > $G/idVendor; echo "$USB_PID" > $G/idProduct
  echo "$USB_FABRIKANT" > $G/strings/0x409/manufacturer; echo "$USB_PRODUCT" > $G/strings/0x409/product
  echo "$USB_SERIE" > $G/strings/0x409/serialnumber
  echo net > $G/configs/c.1/strings/0x409/configuration
  echo "$USB_MAC_TOESTEL" > $G/functions/ecm.0/dev_addr 2>/dev/null
  echo "$USB_MAC_COMPUTER" > $G/functions/ecm.0/host_addr 2>/dev/null
  ln -s $G/functions/ecm.0 $G/configs/c.1/ 2>/dev/null
  ls /sys/class/udc | head -n 1 > $G/UDC 2>/dev/null
  for rs in /sys/class/usb_role/*/role; do echo device > "$rs" 2>/dev/null; done
  sleep 2
  for rs in /sys/class/usb_role/*/role; do echo device > "$rs" 2>/dev/null; done
  ifc=usb0
  for n in /sys/class/net/*; do [ "${n##*/}" = lo ] || ifc=${n##*/}; done
  ifconfig "$ifc" 10.0.0.1 netmask 255.255.255.0 up 2>/dev/null
  # vaste opdrachtregels: het eigen systeem vervangt deze luisteraars later door eigen (alleen-USB) versies
  ( while :; do telnetd -F -l /bin/sh -p 23 2>/dev/null; sleep 1; done ) &
  ( while :; do nc -lp "${USB_SHELL_POORT:-2323}" -e /bin/sh 2>/dev/null; sleep 1; done ) &
  touch $T/usb_kanaal
  log "usb: $USB_PRODUCT on 10.0.0.1 ($ifc), shell on port ${USB_SHELL_POORT:-2323}"
}

# /bin en /sbin zoals een eigen /init ze had: de scripts van het eigen systeem roepen /bin/sh en /bin/busybox aan
bin_paden() {
  [ -e /bin ] || ln -s /ninho/bin /bin
  [ -e /ninho/bin/busybox ] || ln -s /ninho/busybox /ninho/bin/busybox
}

herstel_shell() {
  log "recovery mode: telnet on 10.0.0.1 (USB only)"
  [ -e /dev/ptmx ] || mknod -m 666 /dev/ptmx c 5 2
  mkdir -p /dev/pts
  grep -q " /dev/pts " /proc/mounts || mount -t devpts devpts /dev/pts 2>/dev/null
  if [ -n "$USB_KANAAL" ]; then
    bin_paden
    usb_kanaal
  else
    usb_netwerk "Ninho recovery" && telnetd -b 10.0.0.1 -l /ninho/bin/sh 2>/dev/null
  fi
  while :; do sleep 3600; done
}

# Een gebied op userdata wissen (profiel eigen_systeem.wissen), na bevestiging; daarna opnieuw opstarten.
wissen() {
  toon bevestig_wissen
  if [ -n "$DEV" ] && [ -n "$WIS_OFF" ] && wacht_op_toets 5; then
    log "wipe: $WIS_LEN bytes at $WIS_OFF on $DEV"
    dd if=/dev/zero of="$DEV" bs=4096 seek=$((WIS_OFF / 4096)) count=$((WIS_LEN / 4096)) conv=notrunc 2>/dev/null
    sync
    toon gewist
    sleep 2
  else
    log "wipe: not confirmed"
  fi
  sync
  reboot -f
}

uitzetten() {
  toon start_uit
  log "power off"
  sync
  sleep 1
  poweroff -f
}
