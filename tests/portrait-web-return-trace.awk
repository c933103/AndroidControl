# Summarize only controlled runtime instrumentation data after the first tap.
# Keep order, not log text. This is supporting evidence, never the test gate.
BEGIN { print "case\tdisplay\tevent" }
function emit(event) {
    if (count++ < 48) print route "\t" display "\t" event
    else if (count == 49) print route "\t" display "\tTRACE_TRUNCATED"
}
$0 ~ /^[IVD]\/PortraitWebReturnTest *\([0-9 ]+\): (NEW_TASK|SAME_TASK) [1-9][0-9]* (CLOSE|TAP|FIRST_TAP_DELIVERED|CASE_FAILED)\r?$/ {
    msg = $0
    sub(/^[^:]*: /, "", msg)
    sub(/\r$/, "", msg)
    split(msg, parts, " ")
    if (parts[3] == "CLOSE") {
        if (route != "") emit("INCOMPLETE_WINDOW")
        route = parts[1]
        display = parts[2]
        count = 0
        emit("CLOSE")
    } else if (route == parts[1] && display == parts[2]) {
        emit(parts[3])
        if (parts[3] != "TAP") route = ""
    }
    next
}
route == "" { next }
$0 ~ /^D\/AndroidControlService *\([0-9 ]+\): Portrait focus requested=/ {
    emit("FOCUS_REQUEST")
    next
}
$0 ~ /^I\/ActivityTaskManager *\([0-9 ]+\): / && /org.androidcontrol.app\/.*PortraitFocusActivity/ {
    if ($0 ~ /: START /) emit("BRIDGE_START")
    else if ($0 ~ /: Displayed /) emit("BRIDGE_DISPLAYED")
    next
}
$0 ~ /^W\/InputManager-JNI *\([0-9 ]+\): .*org.androidcontrol.app.*PortraitFocusActivity/ && /disposed/ {
    emit("BRIDGE_WINDOW_CHANNEL_DISPOSED")
    next
}
$0 ~ /^W\/InputDispatcher *\([0-9 ]+\): Not sending touch gesture to .*ActivityRecordInputSink org.androidcontrol.app\/.*PortraitFocusActivity because it is not responsive/ {
    # The platform does not print a display ID on this line. Treat it as a
    # contemporaneous observation, not standalone attribution to the gesture.
    emit("BRIDGE_SINK_REJECT_DISPLAY_UNSPECIFIED")
    next
}
$0 ~ /^I\/InputDispatcher *\([0-9 ]+\): Dropping event because there is no touched window/ {
    if (index($0, "displayId=" display ", action=DOWN,")) emit("TARGET_DISPLAY_DOWN_DROPPED")
    else if (index($0, "displayId=" display ", action=UP,")) emit("TARGET_DISPLAY_UP_DROPPED")
}
END {
    if (route != "") emit("INCOMPLETE_WINDOW")
    if (!count) print "-\t-\tNO_WINDOW_MARKERS"
}
