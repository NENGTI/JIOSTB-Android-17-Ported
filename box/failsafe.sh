#!/system/bin/sh
# Boot failsafe, started by Magisk. Counts boots that never finish; after 3 in a row it reboots to TWRP, which
#   phase "trial" (until you accept the install): restores the whole previous system from the backup
#   phase "kept"  (afterwards)                  : only puts the last good boot image back, /data is not touched
# Off switch: touch /cache/jhs17/failsafe.off
. ${JHS_DIR:-/cache/jhs17}/common.sh
C=$J/failsafe.count; PH=$(cat $J/phase 2>/dev/null)
[ -f $J/failsafe.off ] && exit 0
case "$PH" in trial) W=rollback; T=900;; kept) W=bootrestore; T=300;; *) exit 0;; esac
case "$1" in
early)
  n=$(( $(cat $C 2>/dev/null || echo 0) + 1 )); echo $n > $C; say "failsafe: boot attempt $n ($PH)"
  if [ $n -gt 3 ]; then echo 0 > $C; arm $W && go recovery; fi ;;
late)
  t=0; while [ "$(getprop sys.boot_completed)" != 1 ]; do
    sleep 5; t=$((t+5)); [ $t -ge $T ] && { say "failsafe: no boot after $T s, rebooting"; go system; }
  done
  sleep 60; echo 0 > $C; arm $W; say "failsafe: boot ok after $t s" ;;   # Android deletes the armed script on every boot
esac
