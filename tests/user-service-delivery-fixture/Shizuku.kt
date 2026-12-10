package rikka.shizuku

import android.os.Bundle
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.CountDownLatch
import java.util.concurrent.atomic.AtomicInteger

open class ShizukuProvider {
    open fun onCreate() = true
    open fun call(method: String, arg: String?, extras: Bundle?): Bundle? = Bundle()
    fun disableAutomaticSuiInitialization() {}
}

object ShizukuApiConstants { const val USER_SERVICE_ARG_TOKEN = "fixture-token-key" }

object Shizuku {
    interface OnBinderReceivedListener { fun onBinderReceived() }
    val current = Any()
    val listeners = CopyOnWriteArrayList<OnBinderReceivedListener>()
    val attachments = AtomicInteger()
    var registered = CountDownLatch(1)
    @Volatile var callback: OnBinderReceivedListener? = null
    var immediate = false
    var fail = false
    fun reset() {
        listeners.clear()
        attachments.set(0)
        registered = CountDownLatch(1)
        callback = null
        immediate = false
        fail = false
    }
    fun getBinder() = current
    fun addBinderReceivedListenerSticky(listener: OnBinderReceivedListener, handler: Any) {
        callback = listener
        listeners.add(listener)
        registered.countDown()
        if (immediate) {
            listener.onBinderReceived()
            // A sticky delivery already enqueued by the transport can run again.
            listener.onBinderReceived()
        }
    }
    fun removeBinderReceivedListener(listener: OnBinderReceivedListener) { listeners.remove(listener) }
    fun attachUserService(binder: Any, options: Bundle) {
        attachments.incrementAndGet()
        if (fail) error("fixture attach failure")
    }
}
