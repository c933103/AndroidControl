package org.androidcontrol.app.control;

/** Protect an unfinished display activation without serializing unrelated completed attempts. */
final class PortraitFocusBridgeAdmission {
    static final long RETRY_GUARD_MS = 2_000L;

    private PortraitFocusBridgeAdmission() {}

    /** A null identity is unavailable evidence, not evidence of a non-bridge activity. */
    static final class RootEvidence {
        final int taskId;
        final Boolean topIsBridge;
        final Boolean baseIsBridge;

        RootEvidence(int taskId, Boolean topIsBridge, Boolean baseIsBridge) {
            this.taskId = taskId;
            this.topIsBridge = topIsBridge;
            this.baseIsBridge = baseIsBridge;
        }
    }

    static boolean confirmsPreviousBridgeAbsent(int previousRootTaskId, Iterable<RootEvidence> roots) {
        if (roots == null) return false;
        boolean previousRootSeen = false;
        for (RootEvidence root : roots) {
            if (root == null || root.topIsBridge == null || root.baseIsBridge == null ||
                    root.topIsBridge || root.baseIsBridge) return false;
            if (root.taskId == previousRootTaskId) previousRootSeen = true;
        }
        return previousRootSeen;
    }

    static boolean permits(long elapsed, boolean sameSession, boolean oppositeDisplay,
                           boolean previousRootFocused, boolean previousBridgeConfirmedAbsent) {
        if (elapsed < 0) return false;
        if (elapsed > RETRY_GUARD_MS) return true;
        return sameSession && oppositeDisplay && previousRootFocused && previousBridgeConfirmedAbsent;
    }
}
