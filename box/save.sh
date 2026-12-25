#!/system/bin/sh
# TWRP step 2, after TWRP's own /data backup: copy the partitions, hash everything, build the rollback.
. ${JHS_DIR:-/cache/jhs17}/common.sh
say "== saving partitions"
mount_store 6 || abort_clean "storage vanished during the backup"
D=$(ls -d $STORE/TWRP/BACKUPS/*/jhs17_$SID 2>/dev/null | head -1)
[ -n "$D" ] && [ -s $D/data.info ] && ls $D/data.*.win* >/dev/null 2>&1 || abort_clean "TWRP made no data backup"
M=$B/manifest.sha256; : > $M
for p in boot super recovery vbmeta dtbo logo env bootloader misc param oem odm_ext; do
  d=$(blk $p); [ -n "$d" ] || { say "no $p partition, skipped"; continue; }
  dd if=$d of=$B/$p.img bs=1048576 2>/dev/null; drop
  h=$(sha $B/$p.img); [ -n "$h" ] && [ "$h" = "$(sha $d)" ] || abort_clean "backup of $p does not match the box"
  echo "$h  JHS17/$SID/$p.img" >> $M; say "saved $p"
done
cp $B/boot.img $J/stock_boot.img && [ "$(sha $J/stock_boot.img)" = "$(sha $B/boot.img)" ] || abort_clean "copy of boot to /cache"
# Internal storage ("sdcard"): TWRP leaves it out of its data backup.
tar -czf $B/media0.tar.gz -C $INT --exclude=./TWRP --exclude=./JHS17 . 2>>$LOG && tar -tzf $B/media0.tar.gz >/dev/null 2>&1 || abort_clean "internal storage archive"
echo "$(sha $B/media0.tar.gz)  JHS17/$SID/media0.tar.gz" >> $M
for f in $D/*; do case "$f" in *.log) continue;; esac; echo "$(sha $f)  ${f#$STORE/}" >> $M; done
cp $M $J/manifest.sha256
sed "s|@DATA_BACKUP@|$D|" $J/rollback.ors.in > $J/rollback.ors
grep -q '@' $J/rollback.ors && abort_clean "rollback script incomplete"
res BACKUP PASS; res DATADIR "${D#$STORE/}"; res MANIFEST "$(sha $M)"; res RESULT PASS
say "== backup complete. Returning to Android; the PC copies it next."
sync
