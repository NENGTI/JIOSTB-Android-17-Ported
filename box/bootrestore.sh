#!/system/bin/sh
# TWRP: write the last good Android 17 boot image back. Never touches super or /data.
. ${JHS_DIR:-/cache/jhs17}/common.sh
stopb() { say "BOOT RESTORE STOPPED: $*"; arm bootrestore; stop_here; }
W=$(cat $J/lastgood.sha 2>/dev/null)
[ -n "$W" ] && [ "$(sha $J/lastgood.img)" = "$W" ] || stopb "last good boot image is missing or damaged"
write_dev $J/lastgood.img boot $W $(wc -c < $J/lastgood.img | tr -d ' ') || stopb "boot did not verify"
echo 0 > $J/failsafe.count
