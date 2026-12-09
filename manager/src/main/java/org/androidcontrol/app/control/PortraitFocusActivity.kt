package org.androidcontrol.app.control

import android.app.Activity
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.WindowManager

/** A transparent, separate task that activates a display without relaunching its app. */
class PortraitFocusActivity : Activity() {
    private val main = Handler(Looper.getMainLooper())
    private val finishBridge = Runnable { finishAndRemoveTask() }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE)
        // The task activates the display but has no visible content of its own.
        // Set the window alpha as well as the translucent theme so it does not
        // obscure touches to the game during the focus handoff on Android 12+.
        window.attributes = window.attributes.apply { alpha = 0f }
        // A failed focus transfer must not leave an invisible activity on top.
        main.postDelayed(finishBridge, 1500)
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) main.post(finishBridge)
    }

    override fun onDestroy() {
        main.removeCallbacksAndMessages(null)
        super.onDestroy()
    }
}
