#!/system/bin/sh
# TWRP: put super and boot back. Every source is verified BEFORE the first write.
. ${JHS_DIR:-/cache/jhs17}/common.sh
: > $RES; res SID $SID; res STAGE rollback
say "== ROLLBACK to the previous system"
mount_store 120 || block "backup storage not found (is the stick in the port TWRP can use?)"
say "checking the backup before writing (about 4 minutes)"
( cd $STORE && sha256sum -c $J/manifest.sha256 >/dev/null 2>&1 ) || block "the backup does not verify; nothing was written"
[ "$(sha $J/stock_boot.img)" = "$(sha $B/boot.img)" ] || block "saved boot image differs; nothing was written"
write_dev $B/super.img super $(sha $B/super.img) $(wc -c < $B/super.img | tr -d ' ') || block "super did not verify"
write_dev $J/stock_boot.img boot $(sha $J/stock_boot.img) $(wc -c < $J/stock_boot.img | tr -d ' ') || block "boot did not verify"
[ "$MODE" = internal ] && { mkdir -p $DATA/media/0; }
say "system and boot are back; TWRP restores /data next"
