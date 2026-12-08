package org.androidcontrol.app.shell

import android.content.Context
import android.os.Binder
import android.os.IBinder
import android.os.ParcelFileDescriptor
import android.os.SystemClock
import androidx.annotation.Keep
import java.io.File
import java.io.IOException
import java.util.concurrent.Executors
import kotlin.concurrent.thread

/** Shizuku user service, not an exported Android service. Its UID is the selected backend's UID. */
@Keep
class BuiltInShellService @Keep constructor(context: Context) : IBuiltInShell.Stub() {
    private val managerUid = context.applicationInfo.uid
    private val supervisor = File(context.applicationInfo.nativeLibraryDir, "libbuilt_in_shell.so")
    private val lock = Any()
    // Linux's parent-death signal is tied to the thread that started the helper.
    // Keep that parent thread alive as long as the service lives.
    private val launcher = Executors.newSingleThreadExecutor { task ->
        Thread(task, "built-in-shell-launcher").apply { isDaemon = true }
    }
    private var session: Session? = null

    private fun requireManager() {
        if (Binder.getCallingUid() != managerUid) throw SecurityException("Only AndroidControl may open the built-in shell")
    }

    override fun openSession(owner: IBinder, shellInput: ParcelFileDescriptor, shellOutput: ParcelFileDescriptor) {
        try {
            requireManager()
            synchronized(lock) {
                session?.close()
                val process = launcher.submit<Process> {
                    ProcessBuilder(supervisor.absolutePath, android.os.Process.myPid().toString())
                        .directory(File("/data/local/tmp"))
                        .redirectErrorStream(true)
                        .apply { environment()["TERM"] = "dumb" }
                        .start()
                }.get()
                val next = Session(owner, shellInput, shellOutput, process)
                session = next
                try {
                    next.start()
                } catch (failure: Exception) {
                    next.close()
                    throw failure
                }
            }
        } catch (failure: Exception) {
            runCatching { shellInput.close() }
            runCatching { shellOutput.close() }
            if (failure is SecurityException) throw failure
            throw IllegalStateException("Could not start the built-in shell", failure)
        }
    }

    override fun closeSession(owner: IBinder) {
        requireManager()
        synchronized(lock) { session?.takeIf { it.isOwnedBy(owner) }?.close() }
    }

    // Shizuku sends this lifecycle transaction from its own UID (ADB shell or root).
    override fun destroy() {
        if (Binder.getCallingUid() != android.os.Process.myUid()) {
            throw SecurityException("Only the AndroidControl backend may destroy this service")
        }
        synchronized(lock) { session?.close() }
        System.exit(0)
    }

    private inner class Session(
        private val owner: IBinder,
        shellInput: ParcelFileDescriptor,
        shellOutput: ParcelFileDescriptor,
        private val process: Process,
    ) {
        private val input = ParcelFileDescriptor.AutoCloseInputStream(shellInput)
        private val output = ParcelFileDescriptor.AutoCloseOutputStream(shellOutput)
        private var closing = false
        private var closed = false
        private val death = IBinder.DeathRecipient { runCatching { close() } }

        fun isOwnedBy(candidate: IBinder) = owner == candidate

        fun start() {
            owner.linkToDeath(death, 0)
            // EOF on input means the UI went away, even if the shell hasn't printed anything.
            thread(name = "built-in-shell-input", isDaemon = true) {
                try {
                    val shell = process.outputStream
                    val buffer = ByteArray(8192)
                    while (true) {
                        val count = input.read(buffer)
                        if (count < 0) break
                        shell.write(buffer, 0, count)
                        // Process stdin is buffered; the first short command
                        // must run now, not when the buffer fills or closes.
                        shell.flush()
                    }
                } catch (_: IOException) {
                } finally {
                    runCatching { close() }
                }
            }
            thread(name = "built-in-shell-output", isDaemon = true) {
                try {
                    process.inputStream.copyTo(output)
                } catch (_: IOException) {
                } finally {
                    runCatching { close() }
                }
            }
        }

        fun close() {
            synchronized(lock) {
                if (closed || closing) return
                closing = true
                try {
                    // Android Process.destroy sends SIGTERM to this exact child.
                    // The native supervisor terminates only its own session group.
                    process.destroy()
                    val deadline = SystemClock.elapsedRealtime() + 3_000
                    while (runCatching { process.exitValue() }.exceptionOrNull() is IllegalThreadStateException) {
                        check(SystemClock.elapsedRealtime() < deadline) { "Timed out stopping the built-in shell" }
                        SystemClock.sleep(20)
                    }
                    closed = true
                    if (session === this) session = null
                    runCatching { owner.unlinkToDeath(death, 0) }
                    runCatching { input.close() }
                    runCatching { output.close() }
                } finally {
                    closing = false
                }
            }
        }
    }
}
