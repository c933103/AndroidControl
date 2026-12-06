// SPDX-FileCopyrightText: 2026 AndroidControl contributors
// SPDX-License-Identifier: Apache-2.0
package org.androidcontrol.app.regression
import android.app.ProbeState
import android.os.Bundle
fun main(args: Array<String>) {
    if (args.single() == "decode-progress") {
        val progress = RecorderDecodeProgress()
        progress.queuedInputs = 46; progress.queuedBytes = 6400; progress.inputEos = true
        progress.outputBuffers = 12; progress.outputFrames = 10240
        progress.inputUnavailable = 3; progress.outputUnavailable = 4
        progress.operation(0, 100, 140); progress.operation(0, 200, 210)
        progress.operation(4, 100, 120)
        var result: Map<String, Any>? = null
        progress.onFailure { result = it }
        check(result!!.size == 9 && result!!["queuedInputs"] == 46L && result!!["inputEos"] == true)
        check(result!!["outputFrames"] == 10240L && result!!["outputEos"] == false)
        check(result!!["queuedBytes"] == 6400L && result!!["outputBuffers"] == 12L)
        check(result!!["inputUnavailable"] == 3L && result!!["outputUnavailable"] == 4L)
        val operations = result!!["operations"] as List<*>
        check(operations.size == 5)
        check((operations[0] as Map<*, *>)["totalNs"] == 50L)
        check((operations[0] as Map<*, *>)["maxNs"] == 40L)
        check((operations[4] as Map<*, *>)["totalNs"] == 20L)
        progress.outputEos = true
        repeat(10000) { progress.operation(2, 0, 1) }
        progress.onFailure { result = it }
        check(result!!.size == 9 && result!!["outputEos"] == true)
        RecorderDecodeProgress().onFailure { result = it }
        check(result!!["queuedInputs"] == 0L && result!!["inputEos"] == false)
        val original = IllegalStateException("original timeout")
        val caught = runCatching {
            try { throw original } catch (failure: Throwable) {
                progress.onFailure { error("diagnostic write failed") }
                throw failure
            }
        }.exceptionOrNull()
        check(caught === original)
        println("PASS decode-progress: constant counters/timing and original failure preserved")
        return
    }
    if (args.single() == "encode-progress") {
        val progress = RecorderEncodeProgress()
        progress.recordInput(960); progress.recordInput(480); progress.recordInput(0)
        progress.recordOutput(4, config = true, eos = false)
        progress.recordOutput(124, config = false, eos = false)
        progress.recordOutput(0, config = false, eos = true)
        progress.inputUnavailable = 4; progress.outputUnavailable = 7; progress.formatChanges = 1
        progress.operation(RecorderEncodeProgress.DEQUEUE_INPUT, 100, 145, 3, 10)
        progress.operation(RecorderEncodeProgress.DEQUEUE_INPUT, 200, 210, 11, 10)
        progress.operation(RecorderEncodeProgress.ACQUIRE_INPUT, 0, 37, 2, 5)
        progress.operation(RecorderEncodeProgress.WRITE_PCM, 0, 31, 11, 24)
        progress.operation(RecorderEncodeProgress.QUEUE_INPUT, 0, 41, 28, 30)
        repeat(10000) { progress.operation(RecorderEncodeProgress.DEQUEUE_OUTPUT, 0, 2) }
        var result: Map<String, Any> = emptyMap()
        progress.onFailure { result = it }
        check(result.size == 12 && result["queuedInputs"] == 2L && result["queuedFrames"] == 1440L)
        check(result["inputEos"] == true && result["outputEos"] == true)
        check(result["outputBuffers"] == 3L && result["mediaPackets"] == 1L && result["configPackets"] == 1L)
        check(result["encodedBytes"] == 128L && result["formatChanges"] == 1L)
        check(result["inputUnavailable"] == 4L && result["outputUnavailable"] == 7L)
        val operations = result["operations"] as List<*>
        val fields = operations.map { it as Map<*, *> }
        check(fields.map { it["name"] } == listOf("inputDequeue", "inputAcquire", "pcmWrite", "inputQueue",
            "outputDequeue", "packetCopy", "outputRelease"))
        check(fields[0]["totalNs"] == 55L && fields[0]["maxNs"] == 45L && fields[0]["calls"] == 2L)
        check(fields[0]["cpuTotalNs"] == 7L && fields[0]["cpuSamples"] == 1L)
        check(fields[1]["totalNs"] == 37L && fields[1]["cpuTotalNs"] == 3L)
        check(fields[2]["totalNs"] == 31L && fields[2]["cpuTotalNs"] == 13L)
        check(fields[3]["totalNs"] == 41L && fields[3]["cpuTotalNs"] == 2L)
        check(fields[4]["totalNs"] == 20000L && fields[4]["calls"] == 10000L && fields[4]["cpuSamples"] == 0L)
        RecorderEncodeProgress().onFailure { result = it }
        check(result["queuedInputs"] == 0L && result["inputEos"] == false && result["outputEos"] == false)
        val original = IllegalStateException("original encode timeout")
        val release = IllegalStateException("release error")
        val caught = runCatching {
            var primary: Throwable? = null
            try { throw original } catch (failure: Throwable) {
                primary = failure
                progress.onFailure { error("diagnostic sink failed") }
                throw failure
            } finally { finishRecorderEncoder(primary) { throw release } }
        }.exceptionOrNull()
        check(caught === original && caught.suppressed.single() === release)
        check(runCatching { finishRecorderEncoder(null) { throw release } }.exceptionOrNull() === release)
        println("PASS encode-progress: bounded counters, timings, EOS and original error preserved")
        return
    }
    val runner = RecorderMediaInstrumentation()
    val bundle = Bundle()
    if (args.single() == "diagnostic") bundle.putString("anr_pid", "123")
    if (args.single() == "idle-failure") ProbeState.rejectIdle = true
    runner.onCreate(bundle)
    check("media" !in ProbeState.events && "waitForIdleSync" !in ProbeState.events)
    runner.onStart()
    when (args.single()) {
        "ready" -> {
            check(ProbeState.instrumentationClass == RecorderMediaInstrumentation::class.java.name)
            check(ProbeState.result?.getString("recorder_media") == "PASS") { ProbeState.events.toString() }
            check(ProbeState.events.indexOf("waiting-for-application-idle") < ProbeState.events.indexOf("waitForIdleSync"))
            check(ProbeState.events.indexOf("waitForIdleSync") < ProbeState.events.indexOf("application-idle"))
            check(ProbeState.events.indexOf("application-idle") < ProbeState.events.indexOf("media"))
        }
        "idle-failure" -> {
            check(ProbeState.result?.getString("recorder_media") == "FAIL")
            check("media" !in ProbeState.events && "application-idle" !in ProbeState.events)
        }
        "diagnostic" -> {
            check("diagnostic" in ProbeState.events && "media" !in ProbeState.events)
            check(ProbeState.result?.getString("recorder_anr_diagnostic") == "finished")
        }
        else -> error("Unknown scenario")
    }
    println("PASS ${args.single()}: ${ProbeState.events}")
}
