D=/droid
mkdir -p $D

koppel() {
  dev=$1 off=$2 doel=$3 opties=$4
  l=$(losetup -f) || return 1
  losetup $opties -o "$off" "$l" "$dev" || return 1
  mount -t ext4 -o ro "$l" "$doel" 2>/dev/null || mount -t erofs -o ro "$l" "$doel" 2>/dev/null
}

if ! koppel "$DEV" "$ANDROID_OFF" $D -r; then
  log "android: GSI koppelen mislukt"
  return 1
fi
if [ ! -e $D/system/bin/init ]; then
  log "android: geen /system/bin/init in de GSI; is dit wel een systeemimage?"
  umount $D 2>/dev/null
  return 1
fi

SUPER=$(vind_partitie "${VENDOR_PARTITIE:-super}")
SLOT=$(actieve_slot)
for p in vendor odm vendor_dlkm odm_dlkm system_dlkm; do
  off=""
  [ "$p" = vendor ] && off=$VENDOR_OFF
  [ -z "$off" ] && [ -n "$SUPER" ] && { off=$(lp_vind "$SUPER" "$p$SLOT") || off=$(lp_vind "$SUPER" "$p"); }
  [ -n "$off" ] || continue
  doel=$D/$p
  [ -d "$doel" ] || doel=$D/vendor/$p
  if [ -d "$doel" ] && koppel "$SUPER" "$off" "$doel" -r; then
    log "android: $p gekoppeld (super$SLOT, offset $off)"
  else
    log "android: $p gevonden maar koppelen mislukt"
  fi
done
mkdir -p /vendor && mount -o bind $D/vendor /vendor 2>/dev/null
echo -n /vendor/firmware > /sys/module/firmware_class/parameters/path 2>/dev/null

mount -t proc proc $D/proc
mount -t sysfs sysfs $D/sys
mount -o bind /dev $D/dev
mount -t devpts devpts $D/dev/pts 2>/dev/null
mount -t binder binder $D/dev/binderfs 2>/dev/null
for m in apex linkerconfig metadata mnt tmp; do mount -t tmpfs tmpfs $D/$m 2>/dev/null; done

LD=$(losetup -f)
if [ -n "$DATA_OFF" ] && losetup -o "$DATA_OFF" "$LD" "$DEV"; then
  magic=$(dd if="$LD" bs=1 skip=1080 count=2 2>/dev/null | od -An -tx1 | tr -d ' \n')
  if [ "$magic" != "53ef" ]; then
    log "android: /data voor het eerst aanmaken"
    chroot $D /system/bin/mke2fs -t ext4 -b 4096 -L userdata "$LD" $((DATA_LEN / 4096)) 2>/dev/null
  fi
  mount -t ext4 -o noatime "$LD" $D/data || log "android: /data koppelen mislukt"
fi
grep -q " $D/data " /proc/mounts || { log "android: /data in RAM (niet blijvend)"; mount -t tmpfs tmpfs $D/data; }

mkdir -p $D/sys/fs/selinux
mount -t selinuxfs selinuxfs $D/sys/fs/selinux 2>/dev/null
if [ "$(wc -c < $D/sys/fs/selinux/policy 2>/dev/null)" -lt 1000 ] 2>/dev/null; then
  for p in $D/vendor/etc/selinux/precompiled_sepolicy $D/odm/etc/selinux/precompiled_sepolicy; do
    [ -f "$p" ] && cat "$p" > $D/sys/fs/selinux/load 2>/dev/null && break
  done
fi
echo 0 > $D/sys/fs/selinux/enforce 2>/dev/null

log "android: init starten (experimenteel)"
setsid unshare -p -f --mount-proc=$D/proc chroot $D /system/bin/init second_stage </dev/null >/dev/kmsg 2>&1 &
APID=$!
GESTART=$(cut -d. -f1 /proc/uptime)
while kill -0 $APID 2>/dev/null; do sleep 5; done
DUUR=$(( $(cut -d. -f1 /proc/uptime) - GESTART ))
if [ "$DUUR" -lt 60 ]; then
  log "android: stopte na ${DUUR}s; naar herstelmodus in plaats van een opstartlus"
  return 1
fi
log "android: gestopt na ${DUUR}s, opnieuw opstarten"
sync
reboot -f
