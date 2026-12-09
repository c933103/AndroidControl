package org.androidcontrol.app.control;

/** Protect an unfinished display activation without serializing unrelated completed attempts. */
final class PortraitFocusBridgeAdmission {
    static final long RETRY_GUARD_MS = 2_000L;

    private PortraitFocusBridgeAdmission() {}

    static boolean permits(long elapsed, boolean sameSession, boolean oppositeDisplay,
                           boolean previousRootFocused, boolean previousBridgeConfirmedAbsent) {
        if (elapsed < 0) return false;
        if (elapsed > RETRY_GUARD_MS) return true;
        return sameSession && oppositeDisplay && previousRootFocused && previousBridgeConfirmedAbsent;
    }
}
