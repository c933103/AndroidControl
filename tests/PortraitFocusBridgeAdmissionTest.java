package org.androidcontrol.app.control;

import java.util.Arrays;
import java.util.Collections;
import org.androidcontrol.app.control.PortraitFocusBridgeAdmission.RootEvidence;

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
        RootEvidence prior = new RootEvidence(7, false, false);
        RootEvidence unrelated = new RootEvidence(8, false, false);
        RootEvidence[] incomplete = {
                new RootEvidence(7, null, false), new RootEvidence(7, false, null),
                new RootEvidence(8, null, false), new RootEvidence(8, false, null),
                new RootEvidence(8, true, false), new RootEvidence(8, false, true), null
        };
        check(PortraitFocusBridgeAdmission.confirmsPreviousBridgeAbsent(7, Arrays.asList(prior, unrelated)),
                true, "fully observed prior and other roots prove bridge absent");
        check(PortraitFocusBridgeAdmission.confirmsPreviousBridgeAbsent(7, Collections.singletonList(unrelated)),
                false, "missing prior root never proves absence");
        check(PortraitFocusBridgeAdmission.confirmsPreviousBridgeAbsent(7, null),
                false, "missing root inventory never proves absence");
        for (RootEvidence suspect : incomplete) {
            boolean absence = PortraitFocusBridgeAdmission.confirmsPreviousBridgeAbsent(
                    7, Arrays.asList(prior, suspect, unrelated));
            check(absence, false, "an unknown or known bridge in the task list must block early reversal");
            check(PortraitFocusBridgeAdmission.permits(835, true, true, true, absence), false,
                    "inventory rejection reaches the admission gate");
            check(PortraitFocusBridgeAdmission.permits(2001, true, true, true, absence), true,
                    "an ambiguous inventory does not disable the ordinary retry");
        }
        System.out.println("PASS: 33 checks including null top/base identities in the actual bridge proof");
    }
}
