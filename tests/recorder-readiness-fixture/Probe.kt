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
        progress.snapshot { result = it }
        check(result!!.size == 18 && result!!["queuedInputs"] == 46L && result!!["inputEos"] == true)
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
        progress.snapshot { result = it }
        check(result!!.size == 18 && result!!["outputEos"] == true)
        RecorderDecodeProgress().snapshot { result = it }
        check(result!!["queuedInputs"] == 0L && result!!["inputEos"] == false)
        check((result!!["loop"] as Map<*, *>)["status"] == "not-started")
        for ((cpuStart, cpuEnd, expected) in listOf(
            Triple(100L, 1090L, 990L), Triple(100L, 110L, 10L),
            Triple(-1L, 100L, "unavailable"), Triple(100L, -1L, "unavailable"),
            Triple(100L, 99L, "unavailable")
        )) {
            progress.loopTiming(1000, 2000, cpuStart, cpuEnd, 42)
            progress.snapshot { result = it }
            val loop = result!!["loop"] as Map<*, *>
            check(loop.size == 3 && loop["callerThreadId"] == 42L)
            check(loop["wallNs"] == 1000L && loop["callerCpuNs"] == expected)
        }
        progress.loopTiming(2000, 1000, 100, 110, 42)
        progress.snapshot { result = it }
        check((result!!["loop"] as Map<*, *>)["wallNs"] == "unavailable")
        val timing = RecorderDecodeProgress()
        timing.snapshot { result = it }
        check((result!!["timelineMs"] as Map<*, *>).values.all { it == -1L })
        timing.loopStartMs = 100; timing.deadlineMs = 15100
        timing.inputQueued(200); timing.outputReceived(300)
        timing.inputQueued(14000); timing.inputEnded(14100); timing.outputReceived(14500)
        timing.formatChanges = 1; timing.bufferChanges = 2; timing.timeoutMs = 15101
        timing.snapshot { result = it }
        val timeline = result!!["timelineMs"] as Map<*, *>
        check(timeline == mapOf("loopStart" to 100L, "deadline" to 15100L,
            "firstInput" to 200L, "lastInput" to 14000L, "inputEos" to 14100L,
            "firstOutput" to 300L, "lastOutput" to 14500L,
            "lastProgress" to 14500L, "timeout" to 15101L))
        check(result!!["formatChanges"] == 1L && result!!["bufferChanges"] == 2L)
        repeat(10000) { timing.outputReceived(14501L + it) }
        timing.snapshot { result = it }
        check(result!!.size == 18 && (result!!["timelineMs"] as Map<*, *>).size == 9)
        val phases = RecorderDecodeProgress()
        phases.snapshot { result = it }
        val absent = result!!["initializationCalls"] as List<*>
        check(absent.size == 3)
        check(absent.all { (it as Map<*, *>)["startElapsedNs"] == -1L && it["endElapsedNs"] == -1L && it["returned"] == false })
        phases.phase(0, 123, 456, true)
        phases.phase(1, 500, 600, false)
        phases.snapshot { result = it }
        val calls = result!!["initializationCalls"] as List<*>
        check(calls[0] == mapOf("name" to "create", "startElapsedNs" to 123L, "endElapsedNs" to 456L, "returned" to true))
        check(calls[1] == mapOf("name" to "configure", "startElapsedNs" to 500L, "endElapsedNs" to 600L, "returned" to false))
        check((calls[2] as Map<*, *>)["startElapsedNs"] == -1L)
        check(RecorderDecodeProgress.parseSchedstat("100 200 3\n")!!.contentEquals(longArrayOf(100, 200, 3)))
        for (invalid in listOf("", "1 2", "1 2 3 4", "1 x 3", "-1 2 3", "9223372036854775808 2 3", "1".repeat(129))) {
            check(RecorderDecodeProgress.parseSchedstat(invalid) == null)
        }
        phases.scheduler(longArrayOf(100, 200, 3), longArrayOf(150, 500, 7), 99, 500)
        phases.sampleOperation(0, 100, 140); phases.sampleOperation(0, 200, 210)
        phases.snapshot { result = it }
        check(result!!["callerScheduler"] == mapOf("status" to "observed", "callerTid" to 99,
            "cpuNs" to 50L, "runqueueWaitNs" to 300L, "timeslices" to 4L, "windowWallNs" to 500L))
        val sampleCalls = result!!["sampleOperations"] as List<*>
        check(sampleCalls.size == 5)
        check(sampleCalls[0] == mapOf("name" to "getInputBuffer", "count" to 2L, "totalNs" to 50L, "maxNs" to 40L))
        check((sampleCalls[1] as Map<*, *>)["count"] == 0L)
        for (end in listOf<LongArray?>(null, longArrayOf(1), longArrayOf(90, 500, 7))) {
            phases.scheduler(longArrayOf(100, 200, 3), end, 99, 500)
            phases.snapshot { result = it }
            check((result!!["callerScheduler"] as Map<*, *>)["status"] == "unavailable")
        }
        RecorderDecodeProgress().snapshot { result = it }
        check((result!!["callerScheduler"] as Map<*, *>)["status"] == "not-started")
        val original = IllegalStateException("original timeout")
        val caught = runCatching {
            try { throw original } catch (failure: Throwable) {
                progress.snapshot { error("diagnostic write failed") }
                throw failure
            }
        }.exceptionOrNull()
        check(caught === original)
        val successValue = Any()
        val retainedSuccess = runCatching {
            successValue.also { progress.snapshot { error("success diagnostic publication failed") } }
        }.getOrThrow()
        check(retainedSuccess === successValue)
        progress.snapshot { result = it }
        check(result!!["outputEos"] == true && result!!["inputEos"] == true)
        val init = RecorderDecodeProgress()
        init.snapshot { result = it }
        check((result!!["initializationScheduler"] as Map<*, *>)["status"] == "not-started")
        init.initializationScheduler(longArrayOf(1, 2, 3), longArrayOf(4, 6, 8), 99, 20)
        init.callerState("beforeCreate", { -8 }, { 100 })
        init.snapshot { result = it }
        check(result!!["initializationScheduler"] == mapOf("status" to "observed", "callerTid" to 99,
            "cpuNs" to 3L, "runqueueWaitNs" to 4L, "timeslices" to 5L, "windowWallNs" to 20L))
        check((result!!["callerScheduler"] as Map<*, *>)["status"] == "not-started")
        check((result!!["callerStates"] as Map<*, *>)["beforeCreate"] ==
            mapOf("threadPriority" to -8, "processImportance" to 100))
        for (end in listOf<LongArray?>(null, longArrayOf(1), longArrayOf(0, 6, 8))) {
            init.initializationScheduler(longArrayOf(1, 2, 3), end, 99, 20)
            init.snapshot { result = it }
            check((result!!["initializationScheduler"] as Map<*, *>)["status"] == "unavailable")
        }
        val originalInit = IllegalStateException("original initialization failure")
        val caughtInit = runCatching {
            try { throw originalInit }
            finally {
                init.callerState("onFailure", { error("unsupported") }, { -1 })
                init.initializationScheduler(null, null, 99, -1)
            }
        }.exceptionOrNull()
        check(caughtInit === originalInit)
        init.snapshot { result = it }
        check((result!!["callerStates"] as Map<*, *>)["onFailure"] ==
            mapOf("threadPriority" to "unavailable", "processImportance" to "unavailable"))
        init.callerState("onFailure", { 20 }, { error("unsupported") })
        init.snapshot { result = it }
        check((result!!["callerStates"] as Map<*, *>)["onFailure"] ==
            mapOf("threadPriority" to "unavailable", "processImportance" to "unavailable"))
        println("PASS decode-progress: constant counters/timing and original failure preserved")
        return
    }
    if (args.single() == "encode-progress") {
        val progress = RecorderEncodeProgress()
        progress.recordInput(960, 10); progress.recordInput(480, 25); progress.recordInput(0, 50)
        progress.recordOutput(4, config = true, eos = false, nowNs = 11)
        progress.recordOutput(124, config = false, eos = false, nowNs = 30)
        progress.recordOutput(0, config = false, eos = true, nowNs = 60)
        progress.captureWindow(longArrayOf(100, 200, 4), longArrayOf(120, 230, 7), 71, 0, 75)
        progress.inputUnavailable = 4; progress.outputUnavailable = 7; progress.formatChanges = 1
        progress.operation(RecorderEncodeProgress.DEQUEUE_INPUT, 100, 145, 3, 10)
        progress.operation(RecorderEncodeProgress.DEQUEUE_INPUT, 200, 210, 11, 10)
        progress.operation(RecorderEncodeProgress.ACQUIRE_INPUT, 0, 37, 2, 5)
        progress.operation(RecorderEncodeProgress.WRITE_PCM, 0, 31, 11, 24)
        progress.operation(RecorderEncodeProgress.QUEUE_INPUT, 0, 41, 28, 30)
        repeat(10000) { progress.operation(RecorderEncodeProgress.DEQUEUE_OUTPUT, 0, 2) }
        var result: Map<String, Any> = emptyMap()
        progress.onFailure { result = it }
        check(result.size == 14 && result["queuedInputs"] == 2L && result["queuedFrames"] == 1440L)
        check(progress.windowCaptured)
        check(result["callerScheduler"] == mapOf("status" to "observed", "callerTid" to 71,
            "cpuNs" to 20L, "runqueueWaitNs" to 30L, "timeslices" to 3L, "windowWallNs" to 75L))
        check(result["timelineElapsedNs"] == mapOf("loopStart" to 0L, "loopEnd" to 75L,
            "firstInput" to 10L, "lastInput" to 25L, "inputEos" to 50L,
            "firstMedia" to 30L, "lastMedia" to 30L, "outputEos" to 60L))
        val successful = result
        progress.snapshot { result = it }
        check(result == successful)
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
        val incomplete = RecorderEncodeProgress()
        incomplete.onFailure { result = it }
        check(result["queuedInputs"] == 0L && result["inputEos"] == false && result["outputEos"] == false)
        check(!incomplete.windowCaptured && result["callerScheduler"] == mapOf("status" to "not-started"))
        check((result["timelineElapsedNs"] as Map<*, *>).values.all { it == -1L })
        for ((start, end) in listOf(
            null to longArrayOf(120, 230, 7), longArrayOf(100, 200, 4) to null,
            longArrayOf(100, 200, 4) to longArrayOf(120, 199, 7)
        )) {
            incomplete.captureWindow(start, end, 71, 1, 80)
            incomplete.onFailure { result = it }
            check(incomplete.windowCaptured)
            check(result["callerScheduler"] == mapOf("status" to "unavailable", "callerTid" to 71))
            check((result["timelineElapsedNs"] as Map<*, *>)["outputEos"] == -1L)
        }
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
    val bundle = Bundle().apply { putString("recorder_run_nonce", "a".repeat(32)) }
    if (args.single() == "diagnostic") bundle.putString("anr_pid", "123")
    if (args.single() == "idle-failure") ProbeState.rejectIdle = true
    if (args.single() == "decoder-only") bundle.putString("recorder_mode", "decoder-only")
    if (args.single() == "invalid-mode") {
        bundle.putString("recorder_mode", "not-allowed")
        check(runCatching { runner.onCreate(bundle) }.isFailure)
        check(ProbeState.events.isEmpty())
        println("PASS invalid-mode rejected before start")
        return
    }
    if (args.single() == "invalid-nonce") {
        bundle.putString("recorder_run_nonce", "stale")
        check(runCatching { runner.onCreate(bundle) }.isFailure)
        check("start-thread" !in ProbeState.events)
        println("PASS invalid-nonce rejected before start")
        return
    }
    runner.onCreate(bundle)
    check("media" !in ProbeState.events && "waitForIdleSync" !in ProbeState.events)
    runner.onStart()
    when (args.single()) {
        "decoder-only" -> {
            check(ProbeState.result?.getString("recorder_decoder_probe") == "PASS")
            check(ProbeState.result?.getString("recorder_media") == null)
            check(ProbeState.events.count { it == "decoder-probe" } == 1 && "media" !in ProbeState.events)
        }
        "ready" -> {
            check(ProbeState.instrumentationClass == RecorderMediaInstrumentation::class.java.name)
            check(ProbeState.result?.getString("recorder_media") == "PASS") { ProbeState.events.toString() }
            check(ProbeState.result?.getString("recorder_run_nonce") == "a".repeat(32))
            check(ProbeState.events.indexOf("waiting-for-application-idle") < ProbeState.events.indexOf("waitForIdleSync"))
            check(ProbeState.events.indexOf("waitForIdleSync") < ProbeState.events.indexOf("application-idle"))
            check(ProbeState.events.indexOf("application-idle") < ProbeState.events.indexOf("media"))
            check(ProbeState.events.indexOf("media") < ProbeState.events.indexOf("media-returned"))
            check(ProbeState.events.indexOf("media-returned") < ProbeState.events.indexOf("finish-requested"))
            check(ProbeState.events.indexOf("finish-requested") < ProbeState.events.indexOf("finish"))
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

