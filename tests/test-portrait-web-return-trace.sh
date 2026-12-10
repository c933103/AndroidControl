#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

awk -f portrait-web-return-trace.awk > "$work/observed" <<'LOG'
I/ActivityTaskManager(  10): START unrelated int extra=DO_NOT_INCLUDE
I/PortraitWebReturnTest( 120): NEW_TASK 4 CLOSE
D/AndroidControlService( 485): Portrait focus requested=21; actual=20
I/ActivityTaskManager(  10): START u0 {cmp=org.androidcontrol.app/.control.PortraitFocusActivity}
I/ActivityTaskManager(  10): Displayed org.androidcontrol.app/.control.PortraitFocusActivity: +376ms
I/PortraitWebReturnTest( 120): NEW_TASK 4 TAP
W/InputDispatcher(  12): Not sending touch gesture to 40c86c7 ActivityRecordInputSink org.androidcontrol.app/.control.PortraitFocusActivity because it is not responsive
I/InputDispatcher(  12): Dropping event because there is no touched window on display 45 to receive it: MotionEvent(displayId=45, action=DOWN, unrelated=DO_NOT_INCLUDE)
I/InputDispatcher(  12): Dropping event because there is no touched window on display 4 to receive it: MotionEvent(displayId=4, action=DOWN, eventTime=263129000000)
I/InputDispatcher(  12): Dropping event because there is no touched window on display 4 to receive it: MotionEvent(displayId=4, action=UP, eventTime=263179000000)
W/InputManager-JNI(  10): Input channel object '88fb245 org.androidcontrol.app/org.androidcontrol.app.control.PortraitFocusActivity (client)' was disposed
I/PortraitWebReturnTest( 120): SAME_TASK 4 FIRST_TAP_DELIVERED
I/PortraitWebReturnTest( 120): NEW_TASK 4 CASE_FAILED
I/PortraitWebReturnTest( 120): SAME_TASK 4 CLOSE
I/PortraitWebReturnTest( 120): SAME_TASK 4 TAP
I/PortraitWebReturnTest( 120): SAME_TASK 4 FIRST_TAP_DELIVERED
I/PortraitWebReturnTest( 999): SAME_TASK 4 TAP trailing-unwanted-data
LOG
{
    printf 'case\tdisplay\tevent\n'
    printf 'NEW_TASK\t4\t%s\n' CLOSE FOCUS_REQUEST BRIDGE_START BRIDGE_DISPLAYED TAP \
        BRIDGE_SINK_REJECT_DISPLAY_UNSPECIFIED TARGET_DISPLAY_DOWN_DROPPED TARGET_DISPLAY_UP_DROPPED \
        BRIDGE_WINDOW_CHANNEL_DISPOSED CASE_FAILED
    printf 'SAME_TASK\t4\t%s\n' CLOSE TAP FIRST_TAP_DELIVERED
} > "$work/expected"
diff -u "$work/expected" "$work/observed"

awk -f portrait-web-return-trace.awk </dev/null > "$work/observed"
printf 'case\tdisplay\tevent\n-\t-\tNO_WINDOW_MARKERS\n' > "$work/expected"
diff -u "$work/expected" "$work/observed"

printf 'I/PortraitWebReturnTest( 120): NEW_TASK 4 CLOSE\r\n' | awk -f portrait-web-return-trace.awk > "$work/observed"
printf 'case\tdisplay\tevent\nNEW_TASK\t4\tCLOSE\nNEW_TASK\t4\tINCOMPLETE_WINDOW\n' > "$work/expected"
diff -u "$work/expected" "$work/observed"

{
    printf 'I/PortraitWebReturnTest( 120): NEW_TASK 4 CLOSE\n'
    for ((n=0;n<72;n++)); do printf 'D/AndroidControlService( 485): Portrait focus requested=21; actual=20\n'; done
    printf 'I/PortraitWebReturnTest( 120): NEW_TASK 4 CASE_FAILED\n'
} | awk -f portrait-web-return-trace.awk > "$work/observed"
test "$(wc -l < "$work/observed")" = 50
grep -qx $'NEW_TASK\t4\tTRACE_TRUNCATED' "$work/observed"
echo 'Portrait WebView return trace: both routes, foreign display, redaction, empty and incomplete captures, bounds passed'
