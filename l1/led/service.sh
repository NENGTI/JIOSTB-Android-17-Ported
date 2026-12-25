#!/system/bin/sh
# Front light of the JHSC200 on Android 17 (Magisk module). ONLY for the C200.
# Same idea as franklin_led_feedback in Massacre80's r20, which is written for the D200. On the C200 the two lights are
# wired the other way round: remote_led is GREEN (1 = on) and sys_led is RED (0 = lit, 255 = dark).
#   starting: green blinks    on: green    remote key: red flash    standby: red
M=${0%/*}
G=${LED_G:-/sys/class/leds/remote_led}; R=${LED_R:-/sys/class/leds/sys_led}
awake() { [ "$(getprop debug.tracing.screen_state)" != 1 ]; }
# Lines look like "/dev/input/event5: 0001 0067 00000001": type 1 = key, value 1 = pressed.
keys() {
  while :; do
    getevent -q 2>/dev/null | while read -r d t c v; do
      [ "$t" = 0001 ] && [ "$v" = 00000001 ] && awake || continue
      echo 0 > $R/brightness; sleep 0.07; awake && echo 255 > $R/brightness
    done
    sleep 2
  done
}
[ "$1" = keys ] && { keys; exit; }                                 # used by the test
[ "$(cat /data/adb/jhs17_model 2>/dev/null)" = c200 ] || { touch $M/disable; exit 0; }
[ -w $G/brightness ] && [ -w $R/brightness ] || exit 0
stop franklin_led_feedback
echo none > $R/trigger; echo 255 > $R/brightness
echo 1 > $G/brightness; echo timer > $G/trigger
(
  while [ "$(getprop sys.boot_completed)" != 1 ] || [ "$(getprop init.svc.bootanim)" = running ]; do sleep 1; done
  echo none > $G/trigger; echo 1 > $G/brightness
  keys &
  while :; do                                                      # r20 switches green off at every wake
    if awake; then w=1; else w=0; fi
    if [ "$(cat $G/brightness)" = 0 ]; then n=0; else n=1; fi
    [ $n = $w ] || echo $w > $G/brightness
    sleep 2
  done
) < /dev/null > /dev/null 2>&1 &
echo $! > /dev/jhsc200_led.pid
