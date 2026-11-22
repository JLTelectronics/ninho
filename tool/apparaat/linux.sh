L=$(losetup -f)
if ! losetup -o "$LINUX_OFF" "$L" "$DEV"; then
  log "linux: losetup failed"
  return 1
fi
mkdir -p /mnt/root
if ! mount -t ext4 -o noatime "$L" /mnt/root; then
  log "linux: mounting ext4 failed"
  losetup -d "$L"
  return 1
fi
START=""
for p in /sbin/init /lib/systemd/systemd /usr/lib/systemd/systemd /bin/sh; do
  if [ -x "/mnt/root$p" ] || [ -L "/mnt/root$p" ]; then START=$p; break; fi
done
if [ -z "$START" ]; then
  log "linux: no init found in the image"
  umount /mnt/root; losetup -d "$L"
  return 1
fi
[ -n "$GEEN_USB" ] || usb_netwerk "Ninho Linux"
for d in dev proc sys run tmp; do mkdir -p "/mnt/root/$d" 2>/dev/null; done
if grep -q " /dev " /proc/mounts; then
  mount --move /dev /mnt/root/dev
else
  mount -t tmpfs -o mode=0755,size=4m ninho-dev /mnt/root/dev
  cp -a /dev/. /mnt/root/dev/ 2>/dev/null
  log "linux: /dev copied ($(ls /mnt/root/dev | wc -l) entries)"
fi
mount --move /sys /mnt/root/sys
mount --move /proc /mnt/root/proc
stop_invoer
umount -l /tmp 2>/dev/null
log "linux: start $START"
exec /ninho/busybox env -i TERM=linux HOME=/ PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
  /ninho/busybox switch_root /mnt/root "$START"
