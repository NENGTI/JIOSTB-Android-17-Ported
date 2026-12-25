#!/system/bin/sh
# TWRP, after its /data restore: internal storage, then stop the failsafe.
. ${JHS_DIR:-/cache/jhs17}/common.sh
cp $RLOG $J/rollback_recovery.log 2>/dev/null
grep -qi "restore complete" $RLOG || block "TWRP did not report a complete /data restore"
if [ -s $B/media0.tar.gz ]; then
  mkdir -p $INT && tar -xzf $B/media0.tar.gz -C $INT 2>>$LOG && chown 1023:1023 $DATA/media $INT && { chcon -R u:object_r:media_rw_data_file:s0 $DATA/media 2>>$LOG; say "internal storage restored"; } || say "WARNING: internal storage not fully restored (the archive stays on the stick)"
fi
echo stock > $J/phase; rm -f $ORS
res RESULT PASS; say "== rollback complete, rebooting"; sync
