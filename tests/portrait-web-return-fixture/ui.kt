package org.androidcontrol.app.control

import android.os.Build
import android.view.View

class Panel : View() {
    val windowToken = Any()
    var paused = false
    var destroyed = false
    fun pause() { paused = true }
    fun destroy() { destroyed = true }
}
class Scene(val parent: Any = View()) {
    fun removeView(panel: Panel) = Unit
}
class Status : View() { fun setText(res: Int) = Unit }
class Handler {
    var delay: Long? = null
    fun removeCallbacks(ignored: Runnable) { delay = null }
    fun postDelayed(ignored: Runnable, delay: Long) { this.delay = delay }
}
private object R {
    object string { const val target_portrait_web_returning = 1; const val target_portrait_display_ended = 2 }
}
private object TargetPortraitDisplayClient {
    var submitBrowser: ((String?) -> Unit)? = null
    var submitState: ((Int, String?) -> Unit)? = null
    var stateReads = 0
    fun browser(display: Int, host: Any, visible: Boolean, callback: (String?) -> Unit) {
        check(display == 4 && !visible)
        submitBrowser = callback
    }
    fun state(display: Int, host: Any, callback: (Int, String?) -> Unit) {
        check(display == 4)
        stateReads++
        submitState = callback
    }
    fun link(display: Int, host: Any, callback: (String?) -> Unit) = callback(null)
    fun result(state: Int) {
        val callback = checkNotNull(submitState)
        submitState = null
        callback(state, null)
    }
}
class ViewFixture {
    var webPanel: Panel? = Panel()
    private var webReturning = false
    private var webCloseAcknowledged = false
    private var webCloseGeneration = 0
    private var webReturnChecks = 0
    var launched = true
    var stopping = false
    var isDestroyed = false
    var displayId = 4
    var hostToken = Any()
    var foreground = true
    var surfaceReady = true
    var attachGeneration = 0
    private val scene = Scene()
    val statusView = Status()
    val main = Handler()
    val poll = Runnable { pollSession() }
    var errorMessage: String? = null
    var ended = false
    var hostFocusReleased = false
    fun <T> getSystemService(kind: Class<T>): T = kind.getDeclaredConstructor().newInstance()
    fun getString(res: Int) = res.toString()
    fun updateHostFocusability() { hostFocusReleased = webReturning || webPanel == null }
    fun showFailure(error: String) { errorMessage = error }
    fun finishPreservedSession() { ended = true; stopping = true }
    fun openWebLink(url: String) { error("Unexpected link in fixture") }
    fun close() = closeWebLink()
    fun checkState() = pollSession()

    /* ACTUAL_HOST_METHODS */
}

fun checkViewLifecycle() {
    Build.VERSION.SDK_INT = 33
    ViewFixture().apply {
        val visiblePanel = checkNotNull(webPanel)
        checkState() // A normal active result might already be in-flight.
        close()
        check(webPanel === visiblePanel && !visiblePanel.destroyed)
        check(visiblePanel.visibility == View.INVISIBLE && visiblePanel.paused && hostFocusReleased)
        TargetPortraitDisplayClient.result(1)
        check(webPanel === visiblePanel)
        val reads = TargetPortraitDisplayClient.stateReads
        checkState()
        check(TargetPortraitDisplayClient.stateReads == reads) // No proof before close acknowledgement.
        checkNotNull(TargetPortraitDisplayClient.submitBrowser)(null)
        check(main.delay == 0L)
        checkState()
        TargetPortraitDisplayClient.result(3)
        check(webPanel === visiblePanel && !visiblePanel.destroyed && main.delay == 90L)
        checkState()
        attachGeneration++
        TargetPortraitDisplayClient.result(1)
        check(webPanel === visiblePanel && !visiblePanel.destroyed)
        checkState()
        TargetPortraitDisplayClient.result(1)
        check(webPanel == null && visiblePanel.destroyed && statusView.visibility == View.GONE)
    }
    ViewFixture().apply {
        close()
        checkNotNull(TargetPortraitDisplayClient.submitBrowser)("fixture service unavailable")
        check(errorMessage == "fixture service unavailable")
        check(webPanel != null) // Error never publishes a ready game surface.
    }
    ViewFixture().apply {
        close()
        checkNotNull(TargetPortraitDisplayClient.submitBrowser)(null)
        checkState()
        TargetPortraitDisplayClient.result(2)
        check(ended)
    }
    Build.VERSION.SDK_INT = 35
    ViewFixture().apply {
        val visiblePanel = checkNotNull(webPanel)
        close()
        check(webPanel == null && visiblePanel.destroyed)
    }
    println("PASS host keeps panel logically closing, releases focus, ignores stale active result, rechecks surface, exposes game only on ready, preserves handoff and API35")
}
