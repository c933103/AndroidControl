package org.androidcontrol.app.control

import android.app.Activity
import android.content.pm.ActivityInfo
import android.graphics.Color
import android.graphics.Matrix
import android.os.Binder
import android.os.Bundle
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.view.Gravity
import android.view.MotionEvent
import android.view.SurfaceHolder
import android.view.SurfaceView
import android.view.View
import android.view.WindowInsets
import android.view.WindowManager
import android.widget.Button
import android.widget.FrameLayout
import android.widget.ImageButton
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import org.androidcontrol.app.R

class TargetPortraitDisplayActivity : Activity(), SurfaceHolder.Callback, View.OnTouchListener {
    private lateinit var surfaceView: SurfaceView
    private lateinit var statusView: TextView
    private lateinit var scene: FrameLayout
    private lateinit var controlsBar: LinearLayout
    private lateinit var showControlsButton: ImageButton
    private var controlsCollapsed = false
    private var webPanel: PortraitWebPanel? = null
    private var webReturning = false
    private var webCloseAcknowledged = false
    private var webCloseGeneration = 0
    private var webReturnChecks = 0
    private var displayId = -1
    private var virtualWidth = 0
    private var virtualHeight = 0
    private var stopping = false
    private var launched = false
    private var startAttempted = false
    private var foreground = false
    private var surfaceReady = false
    private var attachGeneration = 0
    private val main = Handler(Looper.getMainLooper())
    private val concealRestoreHandle = Runnable {
        // Keep the overlay touch target and its accessibility label; hide only
        // its pixels so it does not cover the target app after five seconds.
        if (controlsCollapsed && foreground && !stopping && !isDestroyed) {
            showControlsButton.alpha = 0f
        }
    }
    private val hostToken = Binder()
    private val packageNameForSession by lazy {
        PortraitTarget.validate(intent.getStringExtra("portrait_target_package") ?: PortraitTarget.get())
    }
    private val poll = Runnable { pollSession() }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_PORTRAIT
        if (Build.VERSION.SDK_INT >= 33) {
            onBackInvokedDispatcher.registerOnBackInvokedCallback(
                android.window.OnBackInvokedDispatcher.PRIORITY_DEFAULT
            ) { onBackPressed() }
        }
        // System navigation and the explicit controls remain outside the rendered
        // app. A lost surface must never strand the user behind a black screen.
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Color.BLACK)
            setOnApplyWindowInsetsListener { view, insets ->
                // targetSdk 36 enforces edge-to-edge on newer Android. Reserve
                // navigation/cutout space explicitly so the controls stay usable.
                if (Build.VERSION.SDK_INT >= 30) {
                    val types = WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout() or
                        (if (webPanel != null && !webReturning) WindowInsets.Type.ime() else 0)
                    val safe = insets.getInsets(types)
                    view.setPadding(safe.left, safe.top, safe.right, safe.bottom)
                    WindowInsets.CONSUMED
                } else {
                    @Suppress("DEPRECATION")
                    view.setPadding(insets.systemWindowInsetLeft, insets.systemWindowInsetTop,
                        insets.systemWindowInsetRight, insets.systemWindowInsetBottom)
                    @Suppress("DEPRECATION")
                    insets.consumeSystemWindowInsets()
                }
            }
        }
        scene = FrameLayout(this)
        root.addView(scene, LinearLayout.LayoutParams(-1, 0, 1f))
        surfaceView = SurfaceView(this).apply {
            holder.addCallback(this@TargetPortraitDisplayActivity)
            setOnTouchListener(this@TargetPortraitDisplayActivity)
        }
        scene.addView(surfaceView, FrameLayout.LayoutParams(-1, -1))
        statusView = TextView(this).apply {
            setTextColor(Color.WHITE)
            setBackgroundColor(0x99000000.toInt())
            setPadding(24, 16, 24, 16)
            text = getString(R.string.target_portrait_display_starting)
        }
        scene.addView(statusView, FrameLayout.LayoutParams(-2, -2, Gravity.TOP or Gravity.CENTER_HORIZONTAL))
        controlsBar = LinearLayout(this).apply {
            id = R.id.target_portrait_controls_bar
            setBackgroundColor(0xff173333.toInt())
        }
        fun button(label: Int, action: () -> Unit) {
            controlsBar.addView(Button(this).apply {
                text = getString(label)
                isAllCaps = false
                setOnClickListener { action() }
            }, LinearLayout.LayoutParams(0, -2, 1f))
        }
        button(R.string.target_portrait_back) { onBackPressed() }
        button(R.string.target_portrait_phone) { handoffToPhone() }
        button(R.string.target_portrait_close) { stopAndFinish() }

        // The 48dp controls remain reachable even if the target holds focus.
        val touchTarget = (48 * resources.displayMetrics.density + 0.5f).toInt()
        controlsBar.addView(ImageButton(this).apply {
            id = R.id.target_portrait_hide_controls
            setImageResource(R.drawable.ic_outline_arrow_upward_24)
            setColorFilter(Color.WHITE)
            rotation = 180f
            contentDescription = getString(R.string.target_portrait_hide_controls)
            setBackgroundColor(0xff173333.toInt())
            setOnClickListener { setControlsCollapsed(true) }
        }, LinearLayout.LayoutParams(touchTarget, touchTarget))
        root.addView(controlsBar, LinearLayout.LayoutParams(-1, -2))

        showControlsButton = ImageButton(this).apply {
            id = R.id.target_portrait_show_controls
            setImageResource(R.drawable.ic_outline_arrow_upward_24)
            setColorFilter(Color.WHITE)
            contentDescription = getString(R.string.target_portrait_show_controls)
            setBackgroundColor(0xff173333.toInt())
            setOnClickListener { setControlsCollapsed(false) }
        }
        val margin = (8 * resources.displayMetrics.density + 0.5f).toInt()
        scene.addView(showControlsButton,
            FrameLayout.LayoutParams(touchTarget, touchTarget, Gravity.BOTTOM or Gravity.END).apply {
                setMargins(margin, margin, margin, margin)
            })
        setContentView(root)
        setControlsCollapsed(savedInstanceState?.getBoolean(CONTROLS_COLLAPSED_KEY) == true)
        root.requestApplyInsets()
    }

    private fun setControlsCollapsed(collapsed: Boolean) {
        main.removeCallbacks(concealRestoreHandle)
        controlsCollapsed = collapsed
        controlsBar.visibility = if (collapsed) View.GONE else View.VISIBLE
        showControlsButton.visibility = if (collapsed) View.VISIBLE else View.GONE
        showControlsButton.alpha = 1f
        if (collapsed && foreground) {
            main.postDelayed(concealRestoreHandle, RESTORE_HANDLE_TIMEOUT_MS)
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        outState.putBoolean(CONTROLS_COLLAPSED_KEY, controlsCollapsed)
        super.onSaveInstanceState(outState)
    }

    private companion object {
        const val CONTROLS_COLLAPSED_KEY = "portrait_controls_collapsed"
        const val RESTORE_HANDLE_TIMEOUT_MS = 5_000L
    }

    override fun onResume() {
        super.onResume()
        foreground = true
        // A resumed collapsed session briefly makes the recovery handle visible
        // again, even when it had already become fully transparent before pause.
        if (controlsCollapsed) {
            main.removeCallbacks(concealRestoreHandle)
            showControlsButton.alpha = 1f
            main.postDelayed(concealRestoreHandle, RESTORE_HANDLE_TIMEOUT_MS)
        }
        if (!webReturning) webPanel?.resume()
        attachSurface()
    }

    override fun onPause() {
        main.removeCallbacks(concealRestoreHandle)
        foreground = false
        webPanel?.pause()
        surfaceReady = false
        super.onPause()
    }

    override fun onStop() {
        detachSurface()
        super.onStop()
    }

    private fun updateHostFocusability() {
        if (Build.VERSION.SDK_INT >= 35) return
        // Android 13/14 share one focused window. A late host relayout or touch
        // must not reclaim focus from a game that suspends rendering on blur.
        // NOT_FOCUSABLE still permits touch on the surface and exit controls.
        // Web content needs physical-display focus and the IME while it is open.
        if (launched && (webPanel == null || webReturning)) window.addFlags(WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE)
        else window.clearFlags(WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE)
    }

    override fun surfaceCreated(holder: SurfaceHolder) {
        if (displayId >= 0) attachSurface()
        else startWhenSized(holder, surfaceView.width, surfaceView.height)
    }

    private fun startWhenSized(holder: SurfaceHolder, width: Int, height: Int) {
        if (stopping || isDestroyed || startAttempted || !holder.surface.isValid) return
        if (width <= 0 || height <= width) {
            statusView.text = getString(R.string.target_portrait_display_bad_size)
            return
        }
        startAttempted = true
        virtualWidth = width
        virtualHeight = height
        TargetPortraitDisplayClient.start(holder.surface, width, height, resources.displayMetrics.densityDpi,
            hostToken, packageNameForSession, taskId) { id, status ->
            displayId = id
            if (stopping || isDestroyed) {
                if (id >= 0) TargetPortraitDisplayClient.stop(id, false)
                return@start
            }
            launched = id >= 0
            updateHostFocusability()
            if (launched) {
                attachSurface()
                main.post(poll)
            } else {
                statusView.text = status ?: getString(R.string.target_portrait_display_launch_failed)
            }
        }
    }

    private fun attachSurface() {
        if (displayId < 0 || stopping || !::surfaceView.isInitialized) return
        val surface = surfaceView.holder.surface.takeIf { foreground && it.isValid }
        val generation = ++attachGeneration
        surfaceReady = false
        TargetPortraitDisplayClient.attach(displayId, hostToken, surface) { error ->
            if (generation != attachGeneration || stopping || isDestroyed) return@attach
            surfaceReady = error == null && surface != null && surfaceView.holder.surface.isValid && foreground
            if (error != null) showFailure(error)
            else if (surfaceReady) {
                if (webReturning && webCloseAcknowledged) scheduleSessionPoll(0)
                else if (!webReturning) statusView.visibility = View.GONE
            }
        }
    }

    private fun detachSurface() {
        ++attachGeneration
        surfaceReady = false
        if (displayId >= 0 && !stopping) TargetPortraitDisplayClient.attach(displayId, hostToken, null) {}
    }

    override fun surfaceChanged(holder: SurfaceHolder, format: Int, width: Int, height: Int) {
        if (displayId < 0) startWhenSized(holder, width, height) else attachSurface()
    }

    override fun surfaceDestroyed(holder: SurfaceHolder) = detachSurface()

    override fun onTouch(v: View?, event: MotionEvent): Boolean {
        if (webPanel != null || !launched || !surfaceReady || !foreground || displayId < 0 || !surfaceView.holder.surface.isValid) return true
        val width = surfaceView.width.toFloat()
        val height = surfaceView.height.toFloat()
        if (width <= 0f || height <= 0f) return true
        val copy = MotionEvent.obtain(event)
        val matrix = Matrix().apply { setScale(virtualWidth / width, virtualHeight / height) }
        copy.transform(matrix)
        TargetPortraitDisplayClient.inject(displayId, copy)
        copy.recycle()
        return true
    }

    @Deprecated("Deprecated in Android")
    override fun onBackPressed() {
        if (webReturning) return
        if (webPanel != null) webPanel?.back()
        else if (launched && surfaceReady) {
            TargetPortraitDisplayClient.back(displayId, hostToken) { error -> if (error != null) showFailure(error) }
        } else stopAndFinish()
    }

    private fun openWebLink(url: String) {
        if (webPanel != null || stopping || isDestroyed) return
        try {
            val panel = PortraitWebPanel(this) { closeWebLink() }
            webPanel = panel
            updateHostFocusability()
            scene.addView(panel, FrameLayout.LayoutParams(-1, -1))
            (scene.parent as View).requestApplyInsets()
            panel.open(url)
            if (!foreground) panel.pause()
            TargetPortraitDisplayClient.browser(displayId, hostToken, true) { error ->
                if (error != null) { closeWebLink(); showFailure(error) }
            }
        } catch (failure: Throwable) {
            closeWebLink()
            showFailure(getString(R.string.target_web_unavailable))
        }
    }

    private fun closeWebLink() {
        val panel = webPanel ?: return
        if (webReturning) return
        getSystemService(android.view.inputmethod.InputMethodManager::class.java)
            .hideSoftInputFromWindow(panel.windowToken, 0)
        if (Build.VERSION.SDK_INT == 33 && launched && !stopping && displayId >= 0) {
            // Give up browser focus now, but keep the session in "returning"
            // until the daemon verifies the target dispatcher owns input again.
            webReturning = true
            webCloseAcknowledged = false
            webReturnChecks = 0
            val generation = ++webCloseGeneration
            panel.pause()
            panel.visibility = View.INVISIBLE
            updateHostFocusability()
            (scene.parent as View).requestApplyInsets()
            statusView.setText(R.string.target_portrait_web_returning)
            statusView.visibility = View.VISIBLE
            TargetPortraitDisplayClient.browser(displayId, hostToken, false) { error ->
                if (generation != webCloseGeneration || stopping || isDestroyed) return@browser
                if (error != null) showFailure(error)
                else {
                    webCloseAcknowledged = true
                    scheduleSessionPoll(0)
                }
            }
            return
        }
        disposeWebPanel()
        if (!stopping && displayId >= 0) {
            TargetPortraitDisplayClient.browser(displayId, hostToken, false) { error ->
                if (error != null) showFailure(error)
            }
        }
    }

    private fun disposeWebPanel() {
        webPanel?.let {
            scene.removeView(it)
            it.destroy()
        }
        webPanel = null
        webReturning = false
        webCloseAcknowledged = false
        updateHostFocusability()
        (scene.parent as View).requestApplyInsets()
    }

    private fun handoffToPhone() {
        if (!launched || stopping) return
        TargetPortraitDisplayClient.handoff(displayId, hostToken) { error ->
            if (error != null) showFailure(error) else finishPreservedSession()
        }
    }

    private fun scheduleSessionPoll(delay: Long) {
        main.removeCallbacks(poll)
        if (!stopping && !isDestroyed) main.postDelayed(poll, delay)
    }

    private fun pollSession() {
        if (stopping || isDestroyed || displayId < 0) return
        if (webReturning && (!webCloseAcknowledged || !foreground || !surfaceReady)) return
        val generation = webCloseGeneration
        val surfaceGeneration = attachGeneration
        TargetPortraitDisplayClient.state(displayId, hostToken) { state, error ->
            if (stopping || isDestroyed || generation != webCloseGeneration) return@state
            if (state == 2) finishPreservedSession()
            else if (state == 0) {
                launched = false
                surfaceReady = false
                showFailure(error ?: getString(R.string.target_portrait_display_ended))
            } else {
                if (webReturning) {
                    if (!foreground || !surfaceReady || surfaceGeneration != attachGeneration) return@state
                    if (state != 1) {
                        // This is how often we observe the dispatcher, not a
                        // delay after which the game is declared ready.
                        scheduleSessionPoll(if (++webReturnChecks <= 12) 90 else 750)
                        return@state
                    }
                    disposeWebPanel()
                    statusView.visibility = View.GONE
                }
                if (state != 1) {
                    scheduleSessionPoll(750)
                    return@state
                }
                TargetPortraitDisplayClient.link(displayId, hostToken) { url ->
                    if (generation != webCloseGeneration || stopping || isDestroyed) return@link
                    if (url != null && foreground) openWebLink(url)
                    scheduleSessionPoll(750)
                }
            }
        }
    }

    private fun showFailure(message: String) {
        if (isDestroyed || stopping) return
        statusView.text = message
        statusView.visibility = View.VISIBLE
    }

    private fun finishPreservedSession() {
        stopping = true
        launched = false
        surfaceReady = false
        main.removeCallbacks(poll)
        finish()
    }

    private fun stopAndFinish() {
        if (stopping) return
        stopping = true
        launched = false
        surfaceReady = false
        main.removeCallbacks(poll)
        // Leaving the host cannot depend on a long Binder operation. The daemon
        // owns the display and finishes restoration independently after we leave.
        if (displayId >= 0) TargetPortraitDisplayClient.stop(displayId, true) { error ->
            if (error != null) Toast.makeText(applicationContext, error, Toast.LENGTH_LONG).show()
        }
        finish()
    }

    override fun onDestroy() {
        webPanel?.destroy()
        webPanel = null
        launched = false
        surfaceReady = false
        main.removeCallbacksAndMessages(null)
        if (!stopping && displayId >= 0) TargetPortraitDisplayClient.stop(displayId, false)
        super.onDestroy()
    }
}
