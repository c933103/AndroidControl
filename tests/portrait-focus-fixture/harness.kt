package org.androidcontrol.app.control

import android.content.ComponentName
import android.os.Build
import android.os.IBinder
import android.os.SystemClock

class TargetPortraitDisplayActivity
class PortraitFocusActivity

class Task(
    @JvmField val taskId: Int,
    @JvmField val visible: Boolean = true,
    @JvmField val childTaskIds: IntArray = intArrayOf(),
    @JvmField val topActivity: ComponentName? = null,
    @JvmField val baseActivity: ComponentName? = topActivity,
    @JvmField val childTaskNames: Array<String> = emptyArray(),
    @JvmField val topActivityType: Int = 0,
    @JvmField val numActivities: Int = if (topActivity == null) 0 else 1,
    @JvmField val isRunning: Boolean = topActivity != null
)

class Fixture {
    private val targetPortraitSessionLock = Any()
    private var targetPortraitHostToken: IBinder? = object : IBinder {}
    private var portraitHostTaskId = 31
    private var targetPortraitDisplayId = 7
    private var portraitSurfaceAttached = true
    private var portraitBrowserVisible = false
    private var portraitFocusNeedsRefresh = true
    private var lastFocusBridgeAt = 0L
    private var lastPhoneFocusState = ""
    private var unlocked = true
    private val host = ComponentName(TargetPortraitDisplayActivity::class.java.name)
    private var physical = listOf(Task(31, topActivity = host))
    private var virtual = listOf(Task(32))
    private val requests = mutableListOf<Int>()
    private val launches = mutableListOf<List<String>>()
    private var actualRoot = Task(99)
    private var onFocus: () -> Unit = {}
    private fun getActivityTaskManagerService(): Any = this
    private fun isPhoneUnlocked() = unlocked

    private fun invokeActivityTaskManager(atm: Any, method: String, vararg values: Any?): Any? {
        check(atm === this)
        return when (method) {
            "getAllRootTaskInfosOnDisplay" -> if (values.single() == 0) physical else virtual
            "setFocusedRootTask" -> { requests.add(values.single() as Int); onFocus(); null }
            "getFocusedRootTaskInfo" -> actualRoot
            else -> error("unexpected task manager method: " + method)
        }
    }

    private fun runAm(vararg args: String) { launches.add(args.toList()) }

    /* FOCUS_RESTORE */

    fun checkCase(name: String, sdk: Int, prepare: Fixture.() -> Unit, verify: Fixture.() -> Unit) {
        Build.VERSION.SDK_INT = sdk
        SystemClock.now = 3000L
        prepare()
        restoreSessionFocus()
        try { verify() } catch (e: Throwable) { throw IllegalStateException(name, e) }
        println("PASS " + name)
    }

    companion object {
        fun run() {
            Fixture().checkCase("API33 existing no-op still bridges to the virtual display", 33, {}) {
                check(requests == listOf(32)); check(launches.single().slice(0..2) == listOf("start", "--display", "7"))
            }
            Fixture().checkCase("Home takes over during the focus request", 33, {
                onFocus = { physical = listOf(Task(8, topActivity = ComponentName("Launcher"))) }
            }) { check(requests == listOf(32)); check(launches.isEmpty()); check(lastFocusBridgeAt == 0L) }
            Fixture().checkCase("same root id but a native dialog takes over", 33, {
                onFocus = { physical = listOf(Task(31, topActivity = ComponentName("NativeDialog"))) }
            }) { check(launches.isEmpty()) }
            Fixture().checkCase("screen locks during the focus request", 33, { onFocus = { unlocked = false } }) {
                check(launches.isEmpty())
            }
            Fixture().checkCase("surface is detached during the focus request", 33, { onFocus = { portraitSurfaceAttached = false } }) {
                check(launches.isEmpty())
            }
            Fixture().checkCase("another virtual display replaces the session", 33, { onFocus = { targetPortraitDisplayId = 8 } }) {
                check(launches.isEmpty())
            }
            Fixture().checkCase("normal requested focus needs no bridge", 33, { actualRoot = Task(32) }) {
                check(requests == listOf(32)); check(launches.isEmpty())
            }
            Fixture().checkCase("valid grouped portrait root still allows bridge", 33, {
                physical = listOf(Task(80, childTaskIds = intArrayOf(31), topActivity = host))
            }) { check(launches.single()[2] == "7") }
            Fixture().checkCase("API33 WebView still restores physical focus", 33, { portraitBrowserVisible = true }) {
                check(requests == listOf(31)); check(launches.single()[2] == "0")
            }
            if (/* HAS_BRIDGE_ADMISSION */ false) {
                fun Fixture.seedPhysicalBridge() {
                    portraitBrowserVisible = true
                    restoreSessionFocus()
                    check(launches.single()[2] == "0")
                    launches.clear()
                    requests.clear()
                    portraitBrowserVisible = false
                    actualRoot = Task(31)
                    SystemClock.now += 400
                }
                Fixture().checkCase("complete settled bridge proof permits the early reverse", 33, {
                    seedPhysicalBridge()
                }) { check(requests == listOf(32)); check(launches.single()[2] == "7") }
                Fixture().checkCase("unknown base activity does not prove a bridge is gone", 33, {
                    seedPhysicalBridge()
                    physical = listOf(Task(31, topActivity = host, baseActivity = null))
                }) { check(requests == listOf(32)); check(launches.isEmpty()) }
                Fixture().checkCase("bridge hidden at the base of a root prevents early reversal", 33, {
                    seedPhysicalBridge()
                    physical = listOf(Task(31, topActivity = host,
                        baseActivity = ComponentName(PortraitFocusActivity::class.java.name)))
                }) { check(launches.isEmpty()) }
                Fixture().checkCase("host token change invalidates the proof", 33, {
                    seedPhysicalBridge()
                    targetPortraitHostToken = object : IBinder {}
                }) { check(launches.isEmpty()) }
                fun emptyRoot(id: Int = 80, kids: IntArray = intArrayOf(81, 82),
                              names: Array<String> = arrayOf("unknown", "unknown"), type: Int = 0,
                              count: Int = 0, visible: Boolean = false, running: Boolean = false,
                              top: ComponentName? = null) = Task(id, visible, kids, top, null,
                                                                names, type, count, running)
                Fixture().checkCase("anonymous empty two-leaf root does not mask proven settlement", 33, {
                    seedPhysicalBridge()
                    physical += emptyRoot()
                }) { check(launches.single()[2] == "7") }
                listOf(
                    "unseen leaf" to emptyRoot(names = arrayOf("unknown")),
                    "named leaf" to emptyRoot(names = arrayOf("unknown", "test/.Bridge")),
                    "previous root nested" to emptyRoot(kids = intArrayOf(31, 82)),
                    "duplicate leaf" to emptyRoot(kids = intArrayOf(82, 82)),
                    "ordinary activity type" to emptyRoot(type = 1),
                    "zero count cannot override running" to emptyRoot(running = true),
                    "visible root" to emptyRoot(visible = true),
                    "active root" to emptyRoot(count = 1),
                    "active named top cannot be overridden" to emptyRoot(top = ComponentName(TargetPortraitDisplayActivity::class.java.name))
                ).forEach { (label, unrelated) ->
                    Fixture().checkCase(label, 33, {
                        seedPhysicalBridge()
                        physical += unrelated
                    }) { check(launches.isEmpty()) }
                }
                Fixture().checkCase("unknown metadata preserves ordinary late retry", 33, {
                    seedPhysicalBridge()
                    physical = listOf(Task(31, topActivity = host, baseActivity = null))
                    SystemClock.now += 2000
                }) { check(launches.single()[2] == "7") }
            }
            Fixture().checkCase("API35 independent focus stays on physical host", 35, {}) {
                check(requests == listOf(31)); check(launches.isEmpty())
            }
        }
    }
}

fun main() = Fixture.run()
