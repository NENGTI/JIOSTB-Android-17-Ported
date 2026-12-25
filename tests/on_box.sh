#!/system/bin/sh
# Rehearses backup, preflight, flash and rollback with the box's REAL shell and tools (Android or TWRP), on small files
# in /cache/jhs17test (or $1, work folder $2) that stand in for partitions. No real partition is opened. Prints PASS/FAIL lines.
R=${1:-/cache/jhs17test}; Q=${2:-$R/sim}; rm -rf $Q; mkdir -p $Q/blk/by-name $Q/j/seed $Q/usb/JHS17/S1 $Q/data/data $Q/data/media/0 $Q/tmp
export JHS_SIM=1 JHS_DIR=$Q/j JHS_USB=$Q/usb JHS_INT=$Q/data/media/0 JHS_ORS=$Q/ors JHS_BLK=$Q/blk JHS_DATA=$Q/data JHS_RLOG=$Q/tmp/recovery.log JHS_ROOT=
P=0; F=0; t() { if [ "$1" = 0 ]; then P=$((P+1)); echo "PASS $2"; else F=$((F+1)); echo "FAIL $2"; fi; }
h() { sha256sum $1 | cut -d' ' -f1; }
run() { sh $Q/j/$1.sh > $Q/out 2>&1; rc=$?; }
cp $R/box/*.sh $R/box/rollback.ors.in $Q/j/; cd $Q/j
echo 'ANDROID!old' > $Q/blk/by-name/boot; dd if=/dev/urandom bs=1048576 count=2 >> $Q/blk/by-name/boot 2>/dev/null
dd if=/dev/urandom of=$Q/blk/by-name/super bs=1048576 count=5 2>/dev/null
for p in recovery env vbmeta; do dd if=/dev/urandom of=$Q/blk/by-name/$p bs=65536 count=2 2>/dev/null; done
echo movie > $JHS_INT/m.txt; B0=$(h $Q/blk/by-name/boot); S0=$(h $Q/blk/by-name/super); E0=$(h $Q/blk/by-name/env)
echo 'ANDROID!new' > new_boot.img; dd if=/dev/urandom bs=1048576 count=1 >> new_boot.img 2>/dev/null; echo zip > zip.bin
echo TOK > $Q/usb/JHS17/S1/token
echo "SID=S1
TOKEN=TOK
MODE=usb
NEED_KB=1
ZIP=$Q/j/zip.bin
ZIP_SHA=$(h zip.bin)
BOOT_SHA=$(h new_boot.img)
BOOT_SIZE=$(wc -c < new_boot.img | tr -d ' ')
MODEL=c200
KERNEL_SHA=0" > session.conf
sha256sum *.sh session.conf > scripts.sha256
( cd seed; tar -cf magisk.tar -C .. zip.bin; sha256sum magisk.tar > seed.sha256 )
D=$Q/usb/TWRP/BACKUPS/x/jhs17_S1; mkdir -p $D; echo i > $D/data.info; echo d > $D/data.ext4.win000
run save; grep -q RESULT=PASS result.txt; t $? "partitions saved and hashed"
[ "$(h $Q/usb/JHS17/S1/super.img)" = $S0 ]; t $? "super copy matches"
run preflight; [ $rc = 90 ] && grep -q "no_go-ahead" result.txt; t $? "no go-ahead: preflight refuses"
echo TOK > GO; run preflight; grep -q PREFLIGHT=PASS result.txt && [ -s $JHS_ORS ]; t $? "preflight passes, rollback armed"
echo nothing > $JHS_RLOG; run flash_boot; [ $rc = 90 ] && [ "$(h $Q/blk/by-name/boot)" = $B0 ]; t $? "installer failed: boot not written"
{ dd if=/dev/zero bs=4096 count=1; printf 'gDla'; dd if=/dev/zero bs=1048576 count=4; } > $Q/blk/by-name/super 2>/dev/null
echo "INSTALL COMPLETE - super.img flashed" > $JHS_RLOG; run flash_boot; grep -q FLASH=PASS result.txt; t $? "boot written and read back"
run seed; [ -x $Q/data/adb/service.d/00jhs_failsafe.sh ] && [ -f $Q/data/adb/magisk/zip.bin ]; t $? "failsafe seeded"
echo x >> $Q/usb/JHS17/S1/super.img; X=$(h $Q/blk/by-name/super); run rollback_pre; [ $rc = 90 ] && [ "$(h $Q/blk/by-name/super)" = $X ]; t $? "damaged backup: rollback writes nothing"
N=$(wc -c < $Q/usb/JHS17/S1/super.img); head -c $((N-2)) $Q/usb/JHS17/S1/super.img > $Q/s && mv $Q/s $Q/usb/JHS17/S1/super.img
run rollback_pre; [ "$(h $Q/blk/by-name/super)" = $S0 ] && [ "$(h $Q/blk/by-name/boot)" = $B0 ]; t $? "rollback restores super and boot"
rm $JHS_INT/m.txt; echo "[RESTORE COMPLETE]" > $JHS_RLOG; run rollback_post; [ "$(cat $JHS_INT/m.txt)" = movie ] && [ ! -e $JHS_ORS ]; t $? "internal storage restored, failsafe off"
[ "$(h $Q/blk/by-name/env)" = $E0 ]; t $? "env never written"
# Real rooting, if $R/real holds boot.img, magisk.tar, kernel_c200.gz and raw.sha: the real tools, a file as the boot partition
if [ -d $R/real ]; then
  for m in c200 d200; do
    cp $R/real/boot.img new_boot.img; cp $R/real/magisk.tar $R/real/kernel_c200.gz seed/; ( cd seed; sha256sum magisk.tar kernel_c200.gz > seed.sha256 )
    dd if=/dev/zero of=$Q/blk/by-name/boot bs=1048576 count=16 2>/dev/null; dd if=new_boot.img of=$Q/blk/by-name/boot conv=notrunc 2>/dev/null
    grep -v -E "^(BOOT_S|MODEL|KERNEL)" session.conf > c; echo "BOOT_SHA=$(h new_boot.img)
BOOT_SIZE=$(wc -c < new_boot.img | tr -d ' ')
MODEL=$m
KERNEL_SHA=$(cat $R/real/raw.sha)" >> c; mv c session.conf; echo trial > phase; : > result.txt; : > log.txt
    run root; grep -q ROOT=PASS result.txt; t $? "$m: boot rooted with the real Magisk tools ($(cat rooted.sha))"; grep -q ROOT=PASS result.txt || tail -5 log.txt
  done
  cp rooted.img $R/rooted_d200.img
fi
echo "ON_BOX passed=$P failed=$F"; rm -rf $Q
