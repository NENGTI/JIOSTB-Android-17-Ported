#!/system/bin/sh
# Display (C200) and remote settings that r20 does not set (Magisk service.d).
MODEL=$(cat /data/local/jhs17/model 2>/dev/null)
urgent() { [ "$MODEL" = c200 ] && echo "w 0x27c2 0xffff" > /sys/class/vpu/reg 2>/dev/null; }   # display reads win over the GPU: no tearing
[ "$MODEL" = c200 ] && echo 6 > /sys/module/aml_drm/parameters/flush_time 2>/dev/null           # no half-finished frame at the vsync
urgent
while [ "$(getprop sys.boot_completed)" != 1 ]; do sleep 2; done
settings put global power_button_long_press 1                            # hold power = menu, not instant power-off
last=
# Android drops accessibility services on app updates; put the button mapper back
keep() {
  p=${1%%/*}; pm path $p > /dev/null 2>&1 || return
  c=$(settings get secure enabled_accessibility_services); [ "$c" = null ] && c=
  case ":$c:" in *":$1:"*|*":$p/$p${1#*/}:"*) ;;
    *) settings put secure enabled_accessibility_services "${c:+$c:}$1"; settings put secure accessibility_enabled 1;; esac
}
while true; do
  keep com.jio.buttonmapper/.KeyMapperAccessibilityService
  s=$(getprop debug.tracing.screen_state); [ "$s" = 2 ] && [ "$last" != 2 ] && urgent; last=$s
  sleep 10
done
