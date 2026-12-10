package org.androidcontrol.app.control;

import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Read-only Android 13 dispatcher evidence; never overrides input policy. */
public final class PortraitWebInputReadiness {
    private static final Pattern FOCUSED = Pattern.compile("^    displayId=([0-9]+), name='([^']+)'$");
    private static final Pattern WINDOW = Pattern.compile("^      [0-9]+: name='([^']+)', .+$");
    private static final Pattern ALPHA = Pattern.compile(", alpha=([0-9]+(?:[.][0-9]+)?),");
    private static final Pattern REGION = Pattern.compile(
        ", touchableRegion=\\[(-?[0-9]+),(-?[0-9]+)\\]\\[(-?[0-9]+),(-?[0-9]+)\\]");
    private static final String[] BLOCKING_FLAGS = {
        "NOT_VISIBLE", "NOT_TOUCHABLE", "NOT_FOCUSABLE", "NO_INPUT_CHANNEL",
        "PAUSE_DISPATCHING", "DROP_INPUT", "SPY"
    };

    private PortraitWebInputReadiness() {}

    private static boolean visibleTouchableRegion(String line) {
        Matcher alpha = ALPHA.matcher(line);
        Matcher rect = REGION.matcher(line);
        if (!alpha.find() || !rect.find()) return false;
        try {
            return Double.parseDouble(alpha.group(1)) > 0.0
                && Integer.parseInt(rect.group(1)) < Integer.parseInt(rect.group(3))
                && Integer.parseInt(rect.group(2)) < Integer.parseInt(rect.group(4));
        } catch (NumberFormatException malformedCoordinates) {
            return false;
        }
    }

    public static boolean hasTargetInput(String dump, int displayId, String target, String bridgePackage) {
        if (dump == null || dump.length() > 2_000_000 || displayId <= 0
                || target == null || target.isEmpty() || bridgePackage == null || bridgePackage.isEmpty()) return false;
        String id = Integer.toString(displayId);
        boolean dispatcher = false, enabled = false, unfrozen = false, activeDisplay = false;
        boolean decodedTarget = false, inFocused = false, inTargetDisplay = false, inWindows = false;
        String focusName = null;
        for (String raw : dump.split("\n")) {
            String line = raw.endsWith("\r") ? raw.substring(0, raw.length() - 1) : raw;
            if (!dispatcher) {
                dispatcher = line.equals("Input Dispatcher State:");
                continue;
            }
            if (!line.isEmpty() && !line.startsWith(" ")) break;
            if (line.equals("  DispatchEnabled: true") || line.equals("  DispatchEnabled: 1")) enabled = true;
            if (line.equals("  DispatchFrozen: false") || line.equals("  DispatchFrozen: 0")) unfrozen = true;
            if (line.equals("  FocusedDisplayId: " + id)) activeDisplay = true;
            if (line.startsWith("  ") && !line.startsWith("   ")) {
                inFocused = line.equals("  FocusedWindows:");
                inTargetDisplay = line.equals("  Display: " + id);
                inWindows = false;
            }
            if (inFocused) {
                Matcher f = FOCUSED.matcher(line);
                if (f.matches() && f.group(1).equals(id)) {
                    String name = f.group(2);
                    int space = name.indexOf(' ');
                    if (focusName != null || space <= 0 || !name.startsWith(target + "/", space + 1)
                            || name.length() <= space + target.length() + 2) return false;
                    focusName = name;
                }
            }
            if (!inTargetDisplay) continue;
            if (line.startsWith("    ") && !line.startsWith("     ")) inWindows = line.equals("    Windows:");
            Matcher w = WINDOW.matcher(line);
            if (!inWindows || !w.matches()) continue;
            String name = w.group(1);
            // A non-touchable bridge window may have a separate ActivityRecordInputSink.
            if (name.contains(bridgePackage + "/.control.PortraitFocusActivity")
                    || name.contains(bridgePackage + "/org.androidcontrol.app.control.PortraitFocusActivity")) return false;
            if (!name.equals(focusName)) continue;
            if (decodedTarget || !line.contains(", displayId=" + id + ",")
                    || !line.contains(", hasToken=true,")
                    || !line.contains(", inputConfig=")
                    || !visibleTouchableRegion(line)) return false;
            for (String flag : BLOCKING_FLAGS) {
                if (line.contains(flag)) return false;
            }
            decodedTarget = true;
        }
        return dispatcher && enabled && unfrozen && activeDisplay && decodedTarget;
    }
}
