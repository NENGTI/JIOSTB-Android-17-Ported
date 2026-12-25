#!/system/bin/sh
# Internal mode only: empty /data but keep the folders that hold the backup.
. ${JHS_DIR:-/cache/jhs17}/common.sh
[ "$MODE" = internal ] && [ "$(cat $J/phase)" = trial ] || block "wipe called in the wrong state"
[ -s $B/manifest.sha256 ] || block "backup not found before the wipe"
rmx() { chattr -R -i "$1" 2>/dev/null; rm -rf "$1"; }
for e in $DATA/* $DATA/.[!.]*; do [ -e "$e" ] || continue; case "$e" in $DATA/media|$DATA/lost+found) ;; *) rmx "$e";; esac; done
for e in $DATA/media/* $DATA/media/.[!.]*; do [ -e "$e" ] || continue; [ "$e" = $INT ] || rmx "$e"; done
for e in $INT/* $INT/.[!.]*; do [ -e "$e" ] || continue; case "$e" in $INT/TWRP|$INT/JHS17) ;; *) rmx "$e";; esac; done
sync; say "/data emptied, backup kept"
