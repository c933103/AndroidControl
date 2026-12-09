package org.androidcontrol.app

import android.os.Bundle
import androidx.core.os.bundleOf
import moe.shizuku.api.BinderContainer
import org.androidcontrol.app.utils.Logger.LOGGER
import rikka.shizuku.Shizuku
import rikka.shizuku.ShizukuApiConstants.USER_SERVICE_ARG_TOKEN
import rikka.shizuku.ShizukuProvider
import rikka.shizuku.server.ktx.workerHandler
import java.util.concurrent.FutureTask
import java.util.concurrent.TimeUnit
import java.util.concurrent.TimeoutException

class ShizukuManagerProvider : ShizukuProvider() {

    companion object {
        private const val EXTRA_BINDER = "moe.shizuku.privileged.api.intent.extra.BINDER"
        private const val METHOD_SEND_USER_SERVICE = "sendUserService"
    }

    override fun onCreate(): Boolean {
        disableAutomaticSuiInitialization()
        return super.onCreate()
    }

    override fun call(method: String, arg: String?, extras: Bundle?): Bundle? {
        if (extras == null) return null

        return if (method == METHOD_SEND_USER_SERVICE) {
            try {
                extras.classLoader = BinderContainer::class.java.classLoader

                val token = extras.getString(USER_SERVICE_ARG_TOKEN) ?: return null
                val binder = extras.getParcelable<BinderContainer>(EXTRA_BINDER)?.binder ?: return null

                // A sticky callback can already be queued when registration
                // is removed. A cancelled task rejects callbacks that haven't
                // started and allows at most one attachment for this delivery.
                val delivery = FutureTask {
                    Shizuku.attachUserService(binder, bundleOf(
                        USER_SERVICE_ARG_TOKEN to token
                    ))
                    Bundle().apply {
                        putParcelable(EXTRA_BINDER, BinderContainer(Shizuku.getBinder()))
                    }
                }
                val listener = object : Shizuku.OnBinderReceivedListener {
                    override fun onBinderReceived() = delivery.run()
                }

                return try {
                    Shizuku.addBinderReceivedListenerSticky(listener, workerHandler)
                    delivery.get(5, TimeUnit.SECONDS)
                } catch (e: TimeoutException) {
                    LOGGER.e(e, "Binder delivery did not complete in 5s")
                    null
                } catch (e: InterruptedException) {
                    Thread.currentThread().interrupt()
                    LOGGER.e(e, "Binder delivery interrupted")
                    null
                } finally {
                    // No interrupt to an already-running Binder transaction.
                    // Its eventual result cannot be returned to this caller.
                    delivery.cancel(false)
                    Shizuku.removeBinderReceivedListener(listener)
                }
            } catch (e: Throwable) {
                LOGGER.e(e, "sendUserService")
                null
            }
        } else {
            super.call(method, arg, extras)
        }
    }
}
