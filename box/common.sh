# Shared by every on-box script. Runs in TWRP and in Android (root).
# Only super, boot and /data are ever written. session.conf comes from the PC and names this run.
J=${JHS_DIR:-/cache/jhs17}
. $J/session.conf
ZIP=$JHS_ROOT$ZIP                     # JHS_* variables are only set by tests/sim.py
USB=${JHS_USB:-/usb_otg}
INT=${JHS_INT:-/data/media/0}
ORS=${JHS_ORS:-/cache/recovery/openrecoveryscript}
BLK=${JHS_BLK:-/dev/block}
DATA=${JHS_DATA:-/data}
RLOG=${JHS_RLOG:-/tmp/recovery.log}
LOG=$J/log.txt
RES=$J/result.txt
if [ "$MODE" = usb ]; then STORE=$USB; else STORE=$INT; fi
B=$STORE/JHS17/$SID

say()  { echo "$*"; echo "$(cut -d' ' -f1 /proc/uptime) $*" >> $LOG; }
res()  { echo "$1=$2" >> $RES; sync; }
sha()  { sha256sum "$1" 2>/dev/null | cut -d' ' -f1; }
blk()  { for d in $BLK/by-name/$1 $BLK/$1; do [ -e "$d" ] && { echo $d; return; }; done; }
bsize() { if [ -n "$JHS_SIM" ]; then wc -c < "$1" | tr -d ' '; else blockdev --getsize64 "$1"; fi; }
# sha256 of the first N bytes of a device
devsha() { dd if="$1" bs=1048576 count=$(( ($2 + 1048575) / 1048576 )) 2>/dev/null | head -c "$2" | sha256sum | cut -d' ' -f1; }
drop() { [ -n "$JHS_SIM" ] || { sync; echo 3 > /proc/sys/vm/drop_caches; }; }

# Never return: TWRP would otherwise run the next line of the script (for example "format data").
stop_here() { [ -n "$JHS_SIM" ] && exit 90; while true; do sleep 3600; done; }
go() { sync; [ -n "$JHS_SIM" ] && { echo "$1" > $J/sim_reboot; exit 90; }; if [ "$1" = recovery ]; then reboot recovery; else reboot; fi; stop_here; }
# Nothing has been written yet: go straight back to the untouched system.
abort_clean() { say "ABORT: $* - nothing was written, returning to the current system"; res RESULT "FAIL $(echo "$*" | tr ' ' '_')"; rm -f $ORS; go system; }
arm() { cp $J/$1.ors $ORS && chmod 644 $ORS && sync && say "armed: $1"; }
# Rollback cannot continue. Stay armed, so the next entry into recovery tries again.
block() { say "BLOCKED: $*"; res BLOCKED "$(echo "$*" | tr ' ' '_')"; arm rollback; say "Fix the cause, unplug the box, hold the rear button and plug it in to retry."; stop_here; }

mount_store() {
  [ "$MODE" = usb ] || { [ -d $INT ]; return; }
  [ -n "$JHS_SIM" ] && { [ -s $USB/JHS17/$SID/token ]; return; }
  i=0; while [ $i -lt ${1:-24} ]; do
    for d in /dev/block/sd[a-d]1 /dev/block/sd[a-d]; do
      [ -b $d ] || continue
      grep -q " $USB " /proc/mounts || mount $USB 2>/dev/null || mount -t vfat $d $USB 2>/dev/null || mount -t exfat $d $USB 2>/dev/null
      [ "$(cat $B/token 2>/dev/null)" = "$TOKEN" ] && return 0
      umount $USB 2>/dev/null
    done
    sleep 5; i=$((i+1))
  done
  return 1
}
# write_dev <image> <partition> <sha256> <bytes>: write, read back, one retry
write_dev() {
  P=$(blk $2); [ -n "$P" ] || return 1
  case "$2" in super|boot) ;; *) say "refusing to write $2"; return 1;; esac
  for n in 1 2; do
    if [ -n "$JHS_SIM" ]; then dd if="$1" of="$P" bs=1048576 conv=notrunc 2>/dev/null; else dd if="$1" of="$P" bs=1048576 conv=fsync 2>>$LOG; fi
    drop; [ "$(devsha $P $4)" = "$3" ] && { say "$2 written and verified"; return 0; }
    say "$2 readback mismatch (try $n)"
  done
  return 1
}
