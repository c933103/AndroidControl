package org.androidcontrol.app.shell

import android.os.Binder
import androidx.lifecycle.LiveData
import androidx.lifecycle.MutableLiveData
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.InputStreamReader

internal class BuiltInShellViewModel : ViewModel() {
    enum class Status { CONNECTING, READY, STOPPING, ENDED, UNAVAILABLE, STOP_FAILED }
    data class Screen(val status: Status = Status.CONNECTING, val transcript: String = "")

    private val state = MutableLiveData(Screen())
    val screen: LiveData<Screen> = state
    private var current: Session? = null

    private class Session {
        val owner = Binder()
        val commands = Channel<String>(capacity = 16)
        private var closed = false
        private var connection: BuiltInShellConnection? = null
        @Synchronized fun attach(opened: BuiltInShellConnection) {
            if (closed) {
                opened.abandon()
            } else {
                connection = opened
            }
        }
        @Synchronized fun endpoint() = connection

        @Synchronized fun close(backendStopped: Boolean = false) {
            if (closed) return
            closed = true
            commands.cancel()
            if (backendStopped) connection?.close() else connection?.abandon()
            connection = null
        }
    }

    init {
        start()
    }

    fun start() {
        if (current != null) return
        val session = Session()
        current = session
        state.value = Screen()
        viewModelScope.launch {
            var connected = false
            try {
                val connection = withContext(Dispatchers.IO) {
                    BuiltInShellClient.open(session.owner).also { session.attach(it) }
                }
                if (current !== session) return@launch
                connected = true
                state.value = Screen(Status.READY)
                // Independent writer/reader: a blocking foreground command must not block the UI.
                val writer = launch(Dispatchers.IO) {
                    try {
                        val out = connection.output
                        for (line in session.commands) {
                            out.write((line + "\n").toByteArray(Charsets.UTF_8))
                            out.flush()
                        }
                    } catch (cancelled: CancellationException) {
                        throw cancelled
                    } catch (_: Exception) {
                        session.close()
                    }
                }
                try {
                    val reader = InputStreamReader(connection.input, Charsets.UTF_8)
                    val chars = CharArray(4096)
                    while (true) {
                        val chunk = withContext(Dispatchers.IO) {
                            val size = reader.read(chars)
                            if (size < 0) null else String(chars, 0, size)
                        } ?: break
                        if (current !== session) break
                        append(chunk)
                    }
                } finally {
                    session.close()
                    writer.cancel()
                }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                // No command text or backend exception content is logged or sent to another app.
            } finally {
                session.close()
                if (current === session && state.value?.status != Status.STOPPING &&
                    state.value?.status != Status.STOP_FAILED) {
                    current = null
                    state.value = state.value!!.copy(status = if (connected) Status.ENDED else Status.UNAVAILABLE)
                }
            }
        }
    }

    fun send(line: String): Boolean {
        if (line.length > 4096 || state.value?.status != Status.READY) return false
        if (current?.commands?.trySend(line)?.isSuccess != true) return false
        append("> $line\n")
        return true
    }

    fun stop() {
        val session = current ?: return
        val endpoint = session.endpoint() ?: return
        state.value = state.value!!.copy(status = Status.STOPPING)
        viewModelScope.launch {
            val stopped = withContext(Dispatchers.IO) { runCatching { endpoint.stop() }.isSuccess }
            if (current === session) {
                current = null
                session.close(backendStopped = stopped)
                state.value = state.value!!.copy(status = if (stopped) Status.ENDED else Status.STOP_FAILED)
            }
        }
    }

    private fun append(text: String) {
        val before = state.value ?: return
        state.value = before.copy(transcript = (before.transcript + text).takeLast(32_768))
    }

    override fun onCleared() {
        current?.close()
        super.onCleared()
    }
}
