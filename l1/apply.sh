#!/system/bin/sh
# C200: makes Widevine L1, HDCP 1.4 and HD decoding work on Android 17. D200: only step 3, the rest works there as it is.
# Bind mounts and sysfs only: nothing is written to a partition. Removing the two Magisk scripts and restarting undoes it.
#   apply.sh early : from post-fs-data, before the codec and DRM services start
#   apply.sh       : from service.d (decoder firmware, HDCP keys)     FORCE=1 apply.sh : redo now
D=/data/local/jhs17
H=/sys/class/amhdmitx/amhdmitx0
MODEL=$(cat $D/model 2>/dev/null)
case "$MODEL" in c200|d200) ;; *) echo "unknown model, nothing applied"; exit 1;; esac
[ -f /dev/jhs17_done ] && [ "$FORCE" != 1 ] && { echo "already applied this boot"; exit 0; }
wait_for() { n=$1; shift; while [ $n -gt 0 ]; do eval "$@" && return 0; sleep 0.1; n=$((n-1)); done; return 1; }
bind() { [ -s "$1" ] || [ -d "$1" ] || return; chcon $3 "$1"; grep -q " $2 " /proc/mounts || mount -o bind "$1" "$2"; }
V=u:object_r:vendor_file:s0; C=u:object_r:vendor_configs_file:s0
if [ "$MODEL" = c200 ]; then
# 1. This box's own trusted apps (the ones in r20 are signed for the other board), then the two adapter libraries.
chcon -R $V $D/teetz $D/hdcp
bind $D/teetz /vendor/lib/teetz $V
bind $D/libsecmem.so /vendor/lib/libsecmem.so $V
bind $D/liboemcrypto.so /vendor/lib/liboemcrypto.so $V
bind $D/c2-ext.policy /vendor/etc/seccomp_policy/android.hardware.amlogic.media.c2@1.2-extended-seccomp-policy $C
while read p v; do [ -n "$p" ] && echo $v > /sys/module/aml_media/parameters/$p; done < $D/kparams
# Secure video input pool of 12 MB instead of 4 MB: the small one ran full on large frames and playback stopped.
P=/sys/class/dmabuf_manage/dmabuf_manage_config
[ -w $P ] && echo "dmabuf_manage.secure_vdec_config=380" > $P
# 2. Infrared key map of this board's remote.
bind $D/remote.kl /vendor/usr/keylayout/Vendor_0001_Product_0001.kl u:object_r:vendor_keylayout_file:s0
fi
# 3. Hide the secure VP9 decoder: it accepts data but never returns a picture. Apps then choose H.264 or HEVC.
for c in media_codecs_amlogic_video.xml media_codecs_amlogic_performance_video.xml; do bind $D/$c /vendor/etc/$c $C; done
[ "$1" = early ] && { touch /dev/jhs17_early; exit 0; }
[ "$MODEL" = d200 ] && { touch /dev/jhs17_done; echo "codec list applied"; exit 0; }
# 4. Decoder firmware, then this box's HDCP keys, both through its own trusted apps.
start vendor.tee_preload_fw
wait_for 5 '[ "$(getprop init.svc.vendor.tee_preload_fw)" = running ]'
wait_for 50 '[ "$(getprop init.svc.vendor.tee_preload_fw)" = stopped ]'
grep -q 14 $H/hdcp_lstore || LD_LIBRARY_PATH=/vendor/lib $D/hdcp/tee_hdcp > /dev/null 2>&1
[ "$(cat $H/hdcp_mode)" = off ] && { echo 1 > $H/hdcp_mode; wait_for 80 '[ "$(cat $H/hdcp_mode)" != off ]'; }
# 5. Applied after the services had started (first run or FORCE): restart them so they load the new files.
if [ ! -f /dev/jhs17_early ] || [ "$FORCE" = 1 ]; then
  kill $(pidof android.hardware.media.c2@1.2-service) $(pidof android.hardware.drm-service.widevine) 2>/dev/null; sleep 5
fi
touch /dev/jhs17_done
echo "hdcp keys: $(cat $H/hdcp_lstore) mode: $(cat $H/hdcp_mode)"
