#!/system/bin/sh
# TWRP, after the last wipe: carry Wi-Fi over and, put the failsafe where it runs on
# the very first boot. A problem here only costs convenience, so it never triggers the rollback.
. ${JHS_DIR:-/cache/jhs17}/common.sh
say "== seeding /data"
[ -n "$JHS_SIM" ] || grep -q " /data " /proc/mounts || mount /data
if [ -s $J/seed/WifiConfigStore.xml ]; then
  W=$DATA/misc/apexdata/com.android.wifi
  mkdir -p $W && chown 1000:9998 $DATA/misc && chmod 1771 $DATA/misc && chown 0:0 $DATA/misc/apexdata && chmod 711 $DATA/misc/apexdata \
  && chown 0:1000 $W && chmod 771 $W && cp $J/seed/WifiConfigStore.xml $W/ && chown 1000:1000 $W/WifiConfigStore.xml && chmod 600 $W/WifiConfigStore.xml \
  && say "Wi-Fi network carried over" || say "WARNING: Wi-Fi not carried over, set it up on the TV"
  rm -f $J/seed/WifiConfigStore.xml
fi
if [ -s $J/seed/magisk.tar ]; then
  A=$DATA/adb; mkdir -p $A/magisk $A/post-fs-data.d $A/service.d $A/modules && chmod 700 $A \
  && tar -xf $J/seed/magisk.tar -C $A/magisk && chmod -R 755 $A/magisk \
  && printf '#!/system/bin/sh\nsh %s/failsafe.sh early\n' $J > $A/post-fs-data.d/00jhs_failsafe.sh \
  && printf '#!/system/bin/sh\nsetsid sh %s/failsafe.sh late < /dev/null > /dev/null 2>&1 &\n' $J > $A/service.d/00jhs_failsafe.sh \
  && echo $MODEL > $A/jhs17_model && chmod 755 $A/post-fs-data.d/00jhs_failsafe.sh $A/service.d/00jhs_failsafe.sh && chown -R 0:0 $A \
  && { chcon -R u:object_r:adb_data_file:s0 $A 2>/dev/null; say "failsafe installed for the first boot"; } || say "WARNING: failsafe not seeded; use the rear button if the first boot hangs"
fi
cp $RLOG $J/install_recovery_final.log 2>/dev/null
res RESULT PASS
[ "$MODE" = usb ] && cp $LOG $J/*recovery*.log $B/ 2>/dev/null
say "== rebooting into Android 17. The rollback stays armed."
sync
