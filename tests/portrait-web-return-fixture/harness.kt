package org.androidcontrol.app.control

import android.os.IBinder

class Token : IBinder

private const val TARGET = "org.androidcontrol.regression.target"
private const val HOST = "org.androidcontrol.app"

class Fixture {
    private val targetPortraitSessionLock = Any()
    val host = Token()
    var targetPortraitHostToken: IBinder? = host
    var targetPortraitDisplayId = 4
    var portraitHostTaskId = 20
    var handedOffDisplayId = -1
    var handedOffToken: IBinder? = null
    var portraitSurfaceAttached = true
    var unlocked = true
    var ownsDisplay = true
    var targetPackage = TARGET
    var portraitBrowserVisible = false
    var portraitInputSettling = false
    var portraitInputGeneration = 0L
    var portraitPendingLink: String? = null
    var portraitFocusNeedsRefresh = false
    var restores = 0
    var dumps = 0
    var beforeProof: () -> Unit = {}
    var failSnapshot = false
    private val expectedWindow = "a1 " + TARGET + "/.Game"
    private val sink = "      1: name='a2 ActivityRecordInputSink " + HOST +
        "/.control.PortraitFocusActivity', id=9, displayId=4, inputConfig=NO_INPUT_CHANNEL, hasToken=false, synthetic\n"
    val settled = "Input Dispatcher State:\n  DispatchEnabled: true\n  DispatchFrozen: false\n" +
        "  FocusedDisplayId: 4\n  FocusedWindows:\n    displayId=4, name='" + expectedWindow + "'\n" +
        "  Display: 4\n    Windows:\n      0: name='" + expectedWindow + "', id=8, displayId=4, " +
        "inputConfig=0x0, alpha=1.00, touchableRegion=[0,0][320,561], hasToken=true, synthetic\n"
    var dump = settled + sink

    fun isPhoneUnlocked() = unlocked
    fun getActivityTaskManagerService() = Unit
    fun topVisiblePhysicalRoot(service: Unit): Int? = if (ownsDisplay) portraitHostTaskId else null
    fun ownsPortraitPhysicalRoot(root: Int, task: Int) = root == task
    fun restoreSessionFocus() { restores++ }
    fun runCommand(vararg args: String): String {
        check(args.toList() == listOf("/system/bin/dumpsys", "-t", "1", "input"))
        check(!Thread.holdsLock(targetPortraitSessionLock))
        dumps++
        beforeProof()
        if (failSnapshot) error("fixture shell failed")
        return dump
    }
    fun closeWeb() {
        setTargetBrowserVisible(4, host, true)
        check(!portraitInputSettling)
        setTargetBrowserVisible(4, host, false)
    }
    fun status() = getTargetPortraitSessionState(4, host)

    /* ACTUAL_SERVICE_METHODS */
}

fun main() {
    android.os.Build.VERSION.SDK_INT = 33
    Fixture().apply {
        check(status() == 1 && dumps == 0)
        closeWeb()
        check(restores == 2 && portraitFocusNeedsRefresh && !portraitBrowserVisible)
        check(status() == 3 && dumps == 1)  // Same app focused, but bridge sink blocks.
        setTargetBrowserVisible(4, host, false)
        check(portraitInputSettling) // Redundant close cannot clear settling.
        dump = settled
        check(status() == 1 && !portraitInputSettling && dumps == 2)
        check(status() == 1 && dumps == 2)
    }
    Fixture().apply {
        closeWeb()
        dump = settled
        unlocked = false
        check(status() == 3 && dumps == 0)
        unlocked = true
        portraitSurfaceAttached = false
        check(status() == 3 && dumps == 0)
        portraitSurfaceAttached = true
        ownsDisplay = false
        check(status() == 3 && dumps == 1)
        ownsDisplay = true
        check(status() == 1)
    }
    Fixture().apply {
        closeWeb()
        dump = settled
        beforeProof = { portraitInputGeneration++ } // Surface replaced mid-proof.
        check(status() == 3 && portraitInputSettling)
        beforeProof = {}
        check(status() == 1)
    }
    Fixture().apply {
        closeWeb()
        dump = settled
        beforeProof = { setTargetBrowserVisible(4, host, true); setTargetBrowserVisible(4, host, false) }
        check(status() == 3 && portraitInputSettling) // Old proof cannot settle new close.
    }
    Fixture().apply {
        closeWeb()
        dump = settled
        beforeProof = { targetPortraitHostToken = Token() }
        check(status() == 0 && portraitInputSettling)
    }
    Fixture().apply {
        closeWeb()
        dump = settled
        beforeProof = { handedOffDisplayId = 4; handedOffToken = host; targetPortraitDisplayId = -1 }
        check(status() == 2)
    }
    Fixture().apply {
        closeWeb()
        dump = settled
        failSnapshot = true
        check(status() == 3)
        failSnapshot = false
        check(status() == 1)
    }
    android.os.Build.VERSION.SDK_INT = 35
    Fixture().apply {
        closeWeb()
        check(status() == 1 && dumps == 0)
    }
    checkViewLifecycle()
    println("PASS existing return tap blocked by bridge sink, exact-owner readiness, duplicate close, lock, surface, Home, stale snapshots, host replacement, native handoff, shell failure and API35 control")
}
