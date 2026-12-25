#!/system/bin/sh
# Root the boot image that was just installed: patch a copy with Magisk on the box, check it, write it, read it back.
# C200: the kernel is swapped first for the one that works with this board's DRM firmware.
# Runs in TWRP after the install, or later in Android. Any problem leaves the plain Android 17 boot image in place.
. ${JHS_DIR:-/cache/jhs17}/common.sh
if [ -n "$JHS_SIM" ]; then T=${JHS_DATA}/..; elif [ "$(getprop sys.boot_completed)" = 1 ]; then T=/data/local/tmp; else T=/tmp; fi
W=$T/jhs17root; S=$J/seed; P=$(blk boot)
plain_back() {
  [ "$(devsha $P $BOOT_SIZE)" = "$BOOT_SHA" ] && return
  write_dev $J/new_boot.img boot $BOOT_SHA $BOOT_SIZE || { say "the plain boot image did not go back either"; res ROOT FAIL_boot_damaged; arm rollback; go recovery; }
}
no_root() { say "NOT ROOTED: $*. The plain Android 17 boot image is in place"; rm -f $J/rooted.*; plain_back; res ROOT "FAIL_$(echo "$*" | tr ' ' '_')"; cd /; rm -rf $W; exit 0; }
say "== rooting the boot image ($MODEL)"
[ "$(cat $J/phase)" = trial ] || no_root "the install is not on trial"
[ "$(df -k $T | tail -1 | awk '{print $(NF-2)}')" -ge 200000 ] || no_root "not enough room in $T"
( cd $S && sha256sum -c seed.sha256 > /dev/null 2>&1 ) && [ "$(sha $J/new_boot.img)" = "$BOOT_SHA" ] || no_root "a source file is damaged"
rm -rf $W; mkdir -p $W/m $W/v && tar -xf $S/magisk.tar -C $W/m && cp $J/new_boot.img $W/m/base.img && chmod -R 755 $W && cd $W/m || no_root "could not unpack Magisk"
./magiskboot unpack base.img >> $LOG 2>&1 && [ -s kernel ] || no_root "the boot image could not be unpacked"
if [ "$MODEL" = c200 ]; then
  gzip -dc $S/kernel_c200.gz > kernel; [ "$(sha kernel)" = "$KERNEL_SHA" ] || no_root "the C200 kernel is damaged"
  ./magiskboot repack base.img plain.img >> $LOG 2>&1 && [ -s plain.img ] && mv plain.img base.img || no_root "the C200 kernel could not be added"
fi
K=$(sha kernel); D=$(sha dtb); S2=$(sha second)
./magiskboot cleanup > /dev/null 2>&1
BOOTMODE=true KEEPVERITY=true KEEPFORCEENCRYPT=true PREINITDEVICE=data ASH_STANDALONE=1 ./busybox sh ./boot_patch.sh $W/m/base.img >> $LOG 2>&1
[ -s new-boot.img ] || no_root "Magisk could not patch the boot image"
# Take the result apart again: rooted, and nothing else changed
cd $W/v && ../m/magiskboot unpack ../m/new-boot.img > /dev/null 2>&1 || no_root "the rooted image cannot be read"
../m/magiskboot cpio ramdisk.cpio test > /dev/null 2>&1; [ $? = 1 ] || no_root "the rooted image has no Magisk"
[ "$(sha kernel)" = "$K" ] && [ "$(sha dtb)" = "$D" ] && [ "$(sha second)" = "$S2" ] || no_root "the rooted image has an unexpected kernel or device tree"
N=$(wc -c < ../m/new-boot.img | tr -d ' '); [ "$N" -le "$(bsize $P)" ] || no_root "the rooted image is too big"
H=$(sha ../m/new-boot.img); cp ../m/new-boot.img $J/rooted.img && echo $H > $J/rooted.sha && drop && [ "$(sha $J/rooted.img)" = "$H" ] || no_root "could not save the rooted image"
write_dev $J/rooted.img boot $H $N || no_root "the rooted image did not verify on the partition"
cd /; rm -rf $W
res ROOT PASS; say "boot is rooted"
