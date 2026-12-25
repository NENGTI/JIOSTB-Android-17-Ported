#!/system/bin/sh
# TWRP step 1: prove that this recovery can see everything a backup and a rollback need. Writes no partition.
. ${JHS_DIR:-/cache/jhs17}/common.sh
: > $RES; res SID $SID; res STAGE backup
N=0; BAD=0
t() { N=$((N+1)); if [ "$1" = 0 ]; then say "PASS $2"; else say "FAIL $2"; BAD=$((BAD+1)); fi; }
say "== TWRP check, session $SID, storage: $MODE"
for x in sha256sum dd tar cut head grep tail awk od tr wc sed cp chattr gzip df; do command -v $x >/dev/null 2>&1; t $? "tool $x"; done
for x in boot:16777216 recovery:25165824 super:1837105152; do
  p=$(blk ${x%%:*}); [ -n "$p" ] && [ "$(bsize $p)" = "${JHS_SIM_SIZE:-${x##*:}}" ]; t $? "partition ${x%%:*}"
done
[ "$(head -c 8 $(blk boot) 2>/dev/null)" = 'ANDROID!' ]; t $? "boot holds a boot image"
[ "$(head -c 8 $(blk recovery) 2>/dev/null)" = 'ANDROID!' ]; t $? "recovery holds a recovery image"
[ -d $DATA/data ] || [ -d $DATA/app ]; t $? "/data is readable"
mount_store 24; r=$?; t $r "backup storage found (right stick, right port)"
if [ $r = 0 ]; then
  dd if=/dev/urandom of=$J/probe bs=1048576 count=8 2>/dev/null; cp $J/probe $B/probe; drop
  [ -s $J/probe ] && [ "$(sha $J/probe)" = "$(sha $B/probe)" ]; t $? "storage write and read-back"
  rm -f $J/probe $B/probe
  f=$(df -k $STORE | tail -1 | awk '{print $(NF-2)}'); [ "$f" -ge "$NEED_KB" ]; t $? "free space ${f} KB, need $NEED_KB KB"
fi
res TESTS $N; res FAILED $BAD
say "== $N tests, $BAD failed"
[ $BAD = 0 ] || abort_clean "$BAD of $N TWRP tests failed"
res CHECK PASS
