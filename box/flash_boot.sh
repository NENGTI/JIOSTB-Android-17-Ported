#!/system/bin/sh
# TWRP, after the ZIP: go on only if the installer reported success. Any failure starts the rollback at once.
. ${JHS_DIR:-/cache/jhs17}/common.sh
rb() { say "FAILED: $* - starting the rollback"; res RESULT "FAIL $(echo "$*" | tr ' ' '_')"; arm rollback; go recovery; }
cp $RLOG $J/install_recovery.log 2>/dev/null
grep -q "INSTALL COMPLETE - super.img flashed" $RLOG || rb "the system installer did not report success"
[ "$(dd if=$(blk super) bs=1 skip=4096 count=4 2>/dev/null | od -An -tx1 | tr -d ' \n')" = 67446c61 ] || rb "super has no partition table"
[ "$(sha $J/new_boot.img)" = "$BOOT_SHA" ] || rb "new boot hash"
write_dev $J/new_boot.img boot $BOOT_SHA $BOOT_SIZE || rb "boot did not verify"
res FLASH PASS
