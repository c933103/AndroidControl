package org.androidcontrol.app.utils

object Logger {
    val LOGGER = this
    val messages = mutableListOf<String>()
    fun e(error: Throwable, message: String) { messages.add(message) }
}
