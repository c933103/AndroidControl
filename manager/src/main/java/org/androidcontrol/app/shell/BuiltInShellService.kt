package org.androidcontrol.app.shell

import android.content.Context
import android.os.Binder
import android.os.IBinder
import android.os.ParcelFileDescriptor
import androidx.annotation.Keep
import java.io.File
import java.io.IOException
import kotlin.concurrent.thread

/** Shizuku user service, not an exported Android service. Its UID is the selected backend's UID. */
@Keep
class BuiltInShellService @Keep constructor(context: Context) : IBuiltInShell.Stub() {
    private val managerUid = context.applicationInfo.uid
    private val lock = Any()
    private var session: Session? = null

    private fun requireManager() {
        if (Binder.getCallingUid() != managerUid) throw SecurityException("Only AndroidControl may open the built-in shell")
    }

    override fun openSession(owner: IBinder, shellInput: ParcelFileDescriptor, shellOutput: ParcelFileDescriptor) {
        try {
            requireManager()
            synchronized(lock) {
                session?.close()
                val process = ProcessBuilder("/system/bin/sh", "-s")
                    .directory(File("/data/local/tmp"))
                    .redirectErrorStream(true)
                    .apply { environment()["TERM"] = "dumb" }
                    .start()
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
        private var closed = false
        private val death = IBinder.DeathRecipient { close() }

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
                    close()
                }
            }
            thread(name = "built-in-shell-output", isDaemon = true) {
                try {
                    process.inputStream.copyTo(output)
                } catch (_: IOException) {
                } finally {
                    close()
                }
            }
        }

        fun close() {
            synchronized(lock) {
                if (closed) return
                closed = true
                if (session === this) session = null
                runCatching { owner.unlinkToDeath(death, 0) }
                runCatching { input.close() }
                runCatching { output.close() }
                process.destroy()
            }
        }
    }
}
