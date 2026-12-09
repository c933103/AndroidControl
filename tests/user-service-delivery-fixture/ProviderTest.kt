package org.androidcontrol.app

import android.os.Bundle
import androidx.core.os.bundleOf
import moe.shizuku.api.BinderContainer
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicReference
import kotlin.concurrent.thread
import rikka.shizuku.Shizuku
import rikka.shizuku.ShizukuApiConstants.USER_SERVICE_ARG_TOKEN

private const val BINDER = "moe.shizuku.privileged.api.intent.extra.BINDER"
private const val METHOD = "sendUserService"
private fun invoke() = ShizukuManagerProvider().call(
    METHOD, null, bundleOf(USER_SERVICE_ARG_TOKEN to "fixture-value", BINDER to BinderContainer(Any()))
)

fun main(args: Array<String>) {
    Shizuku.reset()
    when (args.single()) {
        "timeout" -> {
            val start = System.nanoTime()
            val reply = invoke()
            val ms = TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - start)
            check(ms in 4500L..9500L) { "Incorrect deadline: ${ms}ms" }
            check(reply == null) { "Timeout returned a non-null empty reply" }
            check(Shizuku.listeners.isEmpty()) { "Listener retained after timeout" }
            Shizuku.callback!!.onBinderReceived()
            check(Shizuku.attachments.get() == 0) { "Late queued callback attached an abandoned request" }
        }
        "success" -> {
            Shizuku.immediate = true
            check(invoke()?.getParcelable<BinderContainer>(BINDER)?.binder === Shizuku.current)
            check(Shizuku.attachments.get() == 1)
            check(Shizuku.listeners.isEmpty())
        }
        "async-success" -> {
            val result = AtomicReference<Bundle?>()
            val waiting = thread { result.set(invoke()) }
            check(Shizuku.registered.await(2, TimeUnit.SECONDS))
            val callback = Shizuku.callback!!
            thread { callback.onBinderReceived() }.join(2000)
            waiting.join(2000)
            check(!waiting.isAlive)
            check(result.get()?.getParcelable<BinderContainer>(BINDER)?.binder === Shizuku.current)
            check(Shizuku.listeners.isEmpty() && Shizuku.attachments.get() == 1)
        }
        "failed-attach" -> {
            Shizuku.immediate = true
            Shizuku.fail = true
            check(invoke() == null)
            check(Shizuku.attachments.get() == 1)
            check(Shizuku.listeners.isEmpty())
        }
        "interrupted" -> {
            val interrupted = AtomicBoolean()
            val result = AtomicReference<Bundle?>()
            val waiting = thread {
                result.set(invoke())
                interrupted.set(Thread.currentThread().isInterrupted)
            }
            check(Shizuku.registered.await(2, TimeUnit.SECONDS))
            waiting.interrupt()
            waiting.join(2000)
            check(!waiting.isAlive && interrupted.get() && result.get() == null)
            check(Shizuku.listeners.isEmpty())
            Shizuku.callback!!.onBinderReceived()
            check(Shizuku.attachments.get() == 0)
        }
        "missing-data" -> {
            val provider = ShizukuManagerProvider()
            check(provider.call(METHOD, null, Bundle()) == null)
            check(provider.call("elsewhere", null, Bundle()) != null)
            check(Shizuku.callback == null && Shizuku.attachments.get() == 0)
        }
        else -> error("unknown check")
    }
    println("PASS: ${args.single()}")
}
