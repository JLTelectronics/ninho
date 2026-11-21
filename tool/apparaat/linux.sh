L=$(losetup -f)
if ! losetup -o "$LINUX_OFF" "$L" "$DEV"; then
  log "linux: losetup mislukt"
  return 1
fi
mkdir -p /mnt/root
if ! mount -t ext4 -o noatime "$L" /mnt/root; then
  log "linux: ext4 koppelen mislukt"
  losetup -d "$L"
  return 1
fi
START=""
for p in /sbin/init /lib/systemd/systemd /usr/lib/systemd/systemd /bin/sh; do
  if [ -x "/mnt/root$p" ] || [ -L "/mnt/root$p" ]; then START=$p; break; fi
done
if [ -z "$START" ]; then
  log "linux: geen init gevonden in het image"
  umount /mnt/root; losetup -d "$L"
  return 1
fi
[ -n "$GEEN_USB" ] || usb_netwerk "Ninho Linux"
for d in dev proc sys run tmp; do mkdir -p "/mnt/root/$d" 2>/dev/null; done
mount --move /dev /mnt/root/dev
mount --move /sys /mnt/root/sys
mount --move /proc /mnt/root/proc
umount -l /tmp 2>/dev/null
log "linux: start $START"
exec /ninho/busybox env -i TERM=linux HOME=/ PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
  /ninho/busybox switch_root /mnt/root "$START"
