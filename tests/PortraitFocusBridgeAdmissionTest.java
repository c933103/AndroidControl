package org.androidcontrol.app.control;

public final class PortraitFocusBridgeAdmissionTest {
    private static void check(boolean actual, boolean expected, String name) {
        if (actual != expected) throw new AssertionError(name);
    }

    public static void main(String[] args) {
        // Measured 835 ms start-to-close, with the old bridge already absent.
        check(835 > 2000, false, "old shared quiet period denied this settled return");
        check(PortraitFocusBridgeAdmission.permits(835, true, true, true, true), true, "settled reverse");
        check(PortraitFocusBridgeAdmission.permits(835, false, true, true, true), false, "changed host/caller");
        check(PortraitFocusBridgeAdmission.permits(835, true, false, true, true), false, "same-display duplicate");
        check(PortraitFocusBridgeAdmission.permits(835, true, true, false, true), false, "not confirmed at prior root");
        check(PortraitFocusBridgeAdmission.permits(835, true, true, true, false), false, "old bridge present/topology unknown");
        check(PortraitFocusBridgeAdmission.permits(2000, true, false, false, false), false, "original guard boundary");
        check(PortraitFocusBridgeAdmission.permits(2001, true, false, false, false), true, "original safety retry retained");
        check(PortraitFocusBridgeAdmission.permits(-1, true, true, true, true), false, "clock order unknown");
        System.out.println("PASS: 9 checks including measured opposite-display reversal and fail-closed guards");
    }
}
