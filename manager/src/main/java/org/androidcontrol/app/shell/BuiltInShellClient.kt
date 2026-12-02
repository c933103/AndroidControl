package org.androidcontrol.app.shell

import android.content.ComponentName
import android.content.ServiceConnection
import android.os.Binder
import android.os.IBinder
import android.os.ParcelFileDescriptor
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import org.androidcontrol.app.BuildConfig
import org.androidcontrol.app.files.RetryingServiceBinding
import rikka.shizuku.Shizuku
import java.io.IOException

internal class BuiltInShellConnection(
    read: ParcelFileDescriptor,
    write: ParcelFileDescriptor,
    private val service: IBuiltInShell,
    private val owner: Binder,
) {
    fun stop() = service.closeSession(owner)

    fun abandon() {
        // ViewModel scope may already be cancelled. Stop before closing any
        // descriptor a worker could be holding while blocked on a full pipe.
        shellCleanup.launch {
            try {
                stop()
            } catch (_: Exception) {
                // The service may have already died; always release our pipes.
            } finally {
                close()
            }
        }
    }

    val input = ParcelFileDescriptor.AutoCloseInputStream(read)
    val output = ParcelFileDescriptor.AutoCloseOutputStream(write)

    fun close() {
        // Close stdin first to signal client departure even if the shell is quiet.
        runCatching { output.close() }
        runCatching { input.close() }
    }
}

private val shellCleanup = CoroutineScope(Dispatchers.IO)

internal object BuiltInShellClient {
    private val args = Shizuku.UserServiceArgs(
        ComponentName(BuildConfig.APPLICATION_ID, BuiltInShellService::class.java.name)
    ).daemon(false)
        .processNameSuffix("built_in_shell")
        .debuggable(BuildConfig.DEBUG)
        .version(BuildConfig.VERSION_CODE)

    private val binding = RetryingServiceBinding<IBuiltInShell, ServiceConnection>(
        isAlive = { it.asBinder().isBinderAlive },
        connection = { connected, disconnected ->
            object : ServiceConnection {
                override fun onServiceConnected(name: ComponentName, binder: IBinder?) {
                    connected(binder?.let { IBuiltInShell.Stub.asInterface(it) })
                }
                override fun onServiceDisconnected(name: ComponentName) = disconnected()
                override fun onBindingDied(name: ComponentName) = disconnected()
                override fun onNullBinding(name: ComponentName) = disconnected()
            }
        },
        bind = { Shizuku.bindUserService(args, it) },
        unbind = { Shizuku.unbindUserService(args, it, false) },
    )

    fun open(owner: Binder): BuiltInShellConnection {
        if (!Shizuku.pingBinder()) throw IOException("AndroidControl is not running")
        val service = binding.requireService(8)
        val (shellInput, write) = ParcelFileDescriptor.createPipe()
        try {
            shellInput.use {
                val (read, shellOutput) = ParcelFileDescriptor.createPipe()
                try {
                    shellOutput.use { service.openSession(owner, shellInput, shellOutput) }
                    return BuiltInShellConnection(read, write, service, owner)
                } catch (failure: Exception) {
                    runCatching { read.close() }
                    throw failure
                }
            }
        } catch (failure: Exception) {
            runCatching { write.close() }
            throw failure
        }
    }
}
