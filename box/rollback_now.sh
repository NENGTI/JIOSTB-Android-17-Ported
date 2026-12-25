#!/system/bin/sh
# Go back to the previous system by hand. Android: adb root; adb shell sh /cache/jhs17/rollback_now.sh
# TWRP: Advanced > Terminal, same command. The backup stick must be plugged in.
. ${JHS_DIR:-/cache/jhs17}/common.sh
[ -s $J/rollback.ors ] || { echo "no backup was made in this session"; exit 1; }
arm rollback && echo "Rebooting into TWRP; it restores the backup by itself." && go recovery
