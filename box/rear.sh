#!/system/bin/sh
# Proof that the rear button reaches TWRP on this box: TWRP is the only thing that runs this.
. ${JHS_DIR:-/cache/jhs17}/common.sh
echo $TOKEN > $J/rear_ok; say "rear button: TWRP reached"; sync
