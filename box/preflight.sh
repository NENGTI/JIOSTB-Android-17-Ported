#!/system/bin/sh
# TWRP, before ANY write: check every file the install and the rollback will use, then arm the rollback.
. ${JHS_DIR:-/cache/jhs17}/common.sh
: > $RES; res SID $SID; res STAGE install
say "== preflight"
[ "$(cat $J/GO 2>/dev/null)" = "$TOKEN" ] || abort_clean "no go-ahead from the PC"
rm -f $J/GO
( cd $J && sha256sum -c scripts.sha256 >/dev/null 2>&1 ) || abort_clean "a script is damaged"
mount_store 24 || abort_clean "backup storage not found"
[ "$(sha $J/manifest.sha256)" = "$(sha $B/manifest.sha256)" ] || abort_clean "backup manifest changed"
say "checking the backup (about 4 minutes)"
( cd $STORE && sha256sum -c $J/manifest.sha256 >/dev/null 2>&1 ) || abort_clean "the backup no longer verifies"
[ -s $J/rollback.ors ] || abort_clean "no rollback script"
[ "$(sha $J/stock_boot.img)" = "$(sha $(blk boot))" ] || abort_clean "boot changed since the backup"
[ "$(sha $B/super.img)" = "$(sha $(blk super))" ] || abort_clean "super changed since the backup"
[ "$(sha $ZIP)" = "$ZIP_SHA" ] || abort_clean "system zip hash"
[ "$(sha $J/new_boot.img)" = "$BOOT_SHA" ] || abort_clean "new boot hash"
( cd $J/seed && sha256sum -c seed.sha256 >/dev/null 2>&1 ) || abort_clean "a file for rooting is damaged"
rm -f $J/rooted.*
[ "$BOOT_SIZE" -le "$(bsize $(blk boot))" ] || abort_clean "new boot too big"
echo trial > $J/phase; echo 0 > $J/failsafe.count
arm rollback || abort_clean "could not arm the rollback"
res PREFLIGHT PASS
say "preflight OK: the rollback is armed"
