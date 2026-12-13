// SPDX-FileCopyrightText: 2026 AndroidControl contributors
// SPDX-License-Identifier: Apache-2.0
package org.androidcontrol.app.regression

import android.app.ActivityManager
import android.content.Context
import android.media.AudioFormat
import android.media.MediaCodec
import android.media.MediaCodecInfo
import android.media.MediaExtractor
import android.media.MediaFormat
import android.os.Debug
import android.os.ParcelFileDescriptor
import android.os.SystemClock
import org.androidcontrol.app.recording.integrations.scrcpy.ScrcpyAudioCodec
import org.androidcontrol.app.recording.integrations.scrcpy.ScrcpyAudioMuxer
import org.androidcontrol.app.recording.integrations.scrcpy.ScrcpyClient
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.DataOutputStream
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.security.MessageDigest
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicReference
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin
import kotlin.math.sqrt

/** Installed Android media checks. Generates PCM; never opens AudioRecord or a telephone API. */
object RecorderMediaChecks {
    private const val RATE = 48000
    private const val CHANNELS = 2
    private const val FRAMES = RATE
    private const val TIMEOUT_MS = 15000L
    private lateinit var evidence: JSONObject
    private lateinit var evidenceFile: File
    private fun checkpoint(event: String, details: String = "") {
        evidence.getJSONArray("lifecycle").put(JSONObject().put("event", event)
            .put("elapsedMs", SystemClock.elapsedRealtime()).put("details", details))
        // Diagnostics must not interrupt native-resource cleanup.
        runCatching { evidenceFile.writeText(evidence.toString(2)) }
            .onFailure { android.util.Log.w("RecorderMediaChecks", "Checkpoint write failed", it) }
    }
    // Only this synthetic instrumentation thread; no process lists or raw proc dump.
    private fun callerSchedstat(tid: Int): LongArray? = runCatching {
        File("/proc/self/task/$tid/schedstat").inputStream().use { stream ->
            val bytes = ByteArray(129)
            var used = 0
            while (used < bytes.size) {
                val count = stream.read(bytes, used, bytes.size - used)
                if (count < 0) break
                used += count
            }
            check(used <= 128)
            RecorderDecodeProgress.parseSchedstat(String(bytes, 0, used, Charsets.US_ASCII))
        }
    }.getOrNull()
    private data class Packet(val pts: Long, val config: Boolean, val bytes: ByteArray)
    private data class Encoded(val name: String, val packets: List<Packet>)
    private inline fun <T> timeEncode(
        progress: RecorderEncodeProgress, phase: Int, action: () -> T
    ): T {
        val cpuStart = runCatching { Debug.threadCpuTimeNanos() }.getOrDefault(-1L)
        val start = SystemClock.elapsedRealtimeNanos()
        try {
            return action()
        } finally {
            val end = SystemClock.elapsedRealtimeNanos()
            val cpuEnd = runCatching { Debug.threadCpuTimeNanos() }.getOrDefault(-1L)
            progress.operation(phase, start, end, cpuStart, cpuEnd)
        }
    }
    private data class Outcome(val error: String?, val finalized: Boolean, val packets: Int)

    fun run(context: Context, runNonce: String) {
        val directory = File(context.cacheDir, "recorder-media").apply { mkdirs() }
        directory.listFiles()?.forEach { check(it.delete()) }
        val report = JSONObject().put("runNonce", runNonce).put("mode", "integration").put("sdk", android.os.Build.VERSION.SDK_INT)
            .put("input", "generated 440 Hz PCM, 48000 Hz stereo, one second")
            .put("scope", "installed MediaCodec, production parser/muxer, pipes; no call, microphone, service/Binder or physical-device acceptance")
        report.put("pid", android.os.Process.myPid()).put("lifecycle", JSONArray())
        evidence = report
        evidenceFile = File(directory, "report.json")
        checkpoint("run-start")
        val cases = JSONArray()
        report.put("cases", cases)
        try {
            for (codec in listOf(ScrcpyAudioCodec.AAC, ScrcpyAudioCodec.OPUS)) {
                val encoded = encode(codec)
                check(encoded.packets.count { !it.config } > 10)
                for (iteration in 1..2) {
                    val file = File(directory, "${codec.cliKey}-$iteration${codec.containerExtension}")
                    val outcome = pipeToMuxer(codec, encoded.packets, file, "valid")
                    check(outcome.error == null && outcome.finalized) { "$codec roundtrip: $outcome" }
                    cases.put(decode(codec, file).put("case", "${codec.cliKey}-roundtrip-$iteration")
                        .put("encoder", encoded.name).put("encodedPackets", outcome.packets)
                        .put("sha256", sha256(file)).put("bytes", file.length()))
                }
                for (mode in listOf("truncated", "empty", "mismatch")) {
                    val file = File(directory, "${codec.cliKey}-$mode${codec.containerExtension}")
                    val outcome = pipeToMuxer(codec, encoded.packets, file, mode)
                    if (mode == "empty") check(outcome.error == null && !outcome.finalized && outcome.packets == 0)
                    else check(outcome.error != null) { "$codec $mode incorrectly reported clean EOF" }
                    if (mode == "mismatch") check(outcome.error == "Synthetic codec mismatch" && !outcome.finalized && outcome.packets == 0)
                    if (mode == "truncated") check(outcome.error == "Audio stream was truncated" && outcome.packets > 0) { "No successful media preceded truncation" }
                    cases.put(JSONObject().put("case", "${codec.cliKey}-$mode")
                        .put("streamError", outcome.error ?: JSONObject.NULL)
                        .put("containerFinalized", outcome.finalized).put("mediaPackets", outcome.packets))
                }
            }
            checkNonSeekableAac()
            cases.put(JSONObject().put("case", "aac-unseekable-output-rejected"))
            report.put("passed", true)
        } catch (failure: Throwable) {
            report.put("passed", false).put("failure", failure.stackTraceToString())
            throw failure
        } finally {
            File(directory, "report.json").writeText(report.toString(2))
        }
    }

    /** Diagnostic stage isolation; never represents the eleven-case integration suite. */
    fun runDecoderProbe(context: Context, fixtureContext: Context, runNonce: String) {
        val directory = File(context.cacheDir, "recorder-media").apply { mkdirs() }
        directory.listFiles()?.forEach { check(it.delete()) }
        val cases = JSONArray()
        val report = JSONObject().put("runNonce", runNonce).put("mode", "decoder-only").put("probePassed", false)
            .put("sdk", android.os.Build.VERSION.SDK_INT).put("pid", android.os.Process.myPid())
            .put("scope", "one pinned synthetic AAC decoder probe; not eleven-case integration acceptance")
            .put("lifecycle", JSONArray()).put("cases", cases)
        evidence = report
        evidenceFile = File(directory, "report.json")
        try {
            val bytes = fixtureContext.assets.open("recorder/synthetic-aac-440hz.m4a").use { it.readBytes() }
            check(bytes.size == 7158) { "Unexpected synthetic fixture size" }
            val file = File(directory, "decoder-input.m4a").apply { writeBytes(bytes) }
            check(sha256(file) == "a917896903bc7944cbb6b7c0eab6743c1fe6f99caefebd27d569ea79677d6bd1") {
                "Synthetic fixture hash mismatch"
            }
            cases.put(decode(ScrcpyAudioCodec.AAC, file).put("case", "aac-decoder-probe")
                .put("sha256", sha256(file)))
            report.put("probePassed", true)
        } catch (failure: Throwable) {
            report.put("failure", failure.stackTraceToString())
            throw failure
        } finally {
            // A diagnostic write cannot replace the original decoder failure.
            runCatching { evidenceFile.writeText(report.toString(2)) }
        }
    }

    private fun encode(codec: ScrcpyAudioCodec): Encoded {
        checkpoint("encoder-create-request", codec.mimeType)
        val encoder = MediaCodec.createEncoderByType(codec.mimeType)
        val name = encoder.name
        val identity = "$name/${System.identityHashCode(encoder)} ${codec.mimeType}"
        checkpoint("encoder-created", identity)
        var started = false
        val packets = mutableListOf<Packet>()
        val progress = RecorderEncodeProgress()
        var primaryFailure: Throwable? = null
        val callerTid = android.os.Process.myTid()
        var schedulerStart: LongArray? = null
        var loopStartNs = -1L
        try {
            val format = MediaFormat.createAudioFormat(codec.mimeType, RATE, CHANNELS).apply {
                setInteger(MediaFormat.KEY_BIT_RATE, codec.defaultBitRate)
                setInteger(MediaFormat.KEY_PCM_ENCODING, AudioFormat.ENCODING_PCM_16BIT)
                if (codec == ScrcpyAudioCodec.AAC) setInteger(MediaFormat.KEY_AAC_PROFILE, MediaCodecInfo.CodecProfileLevel.AACObjectLC)
            }
            checkpoint("encoder-configure-request", identity)
            encoder.configure(format, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE)
            checkpoint("encoder-configured", identity)
            encoder.start(); started = true
            checkpoint("encoder-started", identity)
            var supplied = 0
            var inputEnded = false
            var outputEnded = false
            // Two bounded reads per encoder loop, not one per buffer.
            schedulerStart = callerSchedstat(callerTid)
            loopStartNs = SystemClock.elapsedRealtimeNanos()
            val deadline = SystemClock.elapsedRealtime() + TIMEOUT_MS
            val info = MediaCodec.BufferInfo()
            while (!outputEnded) {
                check(SystemClock.elapsedRealtime() < deadline) { "Encoder timeout: $name" }
                if (!inputEnded) {
                    val index = timeEncode(progress, RecorderEncodeProgress.DEQUEUE_INPUT) {
                        encoder.dequeueInputBuffer(10000)
                    }
                    if (index < 0) progress.inputUnavailable++
                    if (index >= 0) {
                        val buffer = timeEncode(progress, RecorderEncodeProgress.ACQUIRE_INPUT) {
                            checkNotNull(encoder.getInputBuffer(index)).apply { clear(); order(ByteOrder.LITTLE_ENDIAN) }
                        }
                        val count = minOf(960, FRAMES - supplied, buffer.remaining() / (CHANNELS * 2))
                        check(count > 0 || supplied == FRAMES)
                        val pts = 1_000_000L + supplied * 1_000_000L / RATE
                        timeEncode(progress, RecorderEncodeProgress.WRITE_PCM) {
                            repeat(count) { frame ->
                                val value = (6000 * sin(2 * PI * 440 * (supplied + frame) / RATE)).toInt().toShort()
                                repeat(CHANNELS) { buffer.putShort(value) }
                            }
                        }
                        val flags = if (count == 0) MediaCodec.BUFFER_FLAG_END_OF_STREAM else 0
                        timeEncode(progress, RecorderEncodeProgress.QUEUE_INPUT) {
                            encoder.queueInputBuffer(index, 0, count * CHANNELS * 2, pts, flags)
                        }
                        supplied += count
                        inputEnded = count == 0
                        progress.recordInput(count, SystemClock.elapsedRealtimeNanos())
                    }
                }
                val index = timeEncode(progress, RecorderEncodeProgress.DEQUEUE_OUTPUT) {
                    encoder.dequeueOutputBuffer(info, 10000)
                }
                if (index == MediaCodec.INFO_TRY_AGAIN_LATER) progress.outputUnavailable++
                if (index == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) progress.formatChanges++
                if (index >= 0) {
                    val config = info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG != 0
                    val eos = info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0
                    progress.recordOutput(info.size, config, eos, SystemClock.elapsedRealtimeNanos())
                    var copyFailure: Throwable? = null
                    try {
                        timeEncode(progress, RecorderEncodeProgress.COPY_OUTPUT) {
                            if (info.size > 0) {
                                val buffer = checkNotNull(encoder.getOutputBuffer(index)).duplicate()
                                buffer.position(info.offset); buffer.limit(info.offset + info.size)
                                val bytes = ByteArray(info.size); buffer.get(bytes)
                                packets.add(Packet(info.presentationTimeUs, config,
                                    if (config && codec == ScrcpyAudioCodec.OPUS) opusHeader(bytes) else bytes))
                            }
                            outputEnded = eos
                        }
                    } catch (failure: Throwable) {
                        copyFailure = failure
                        throw failure
                    } finally {
                        timeEncode(progress, RecorderEncodeProgress.RELEASE_OUTPUT) {
                            finishRecorderEncoder(copyFailure) { encoder.releaseOutputBuffer(index, false) }
                        }
                    }
                }
            }
            val loopEndNs = SystemClock.elapsedRealtimeNanos()
            progress.captureWindow(schedulerStart, callerSchedstat(callerTid), callerTid, loopStartNs, loopEndNs)
            check(packets.firstOrNull()?.config == true) { "Encoder did not emit initial CSD: $name" }
            check(packets.filter { !it.config }.all { it.pts >= 0 })
            val packetDigest = MessageDigest.getInstance("SHA-256")
            packets.forEach { packetDigest.update(it.bytes) }
            val payloadHash = packetDigest.digest().joinToString("") { "%02x".format(it) }
            progress.snapshot { snapshot ->
                val results = evidence.optJSONArray("encoderSuccess") ?: JSONArray().also { evidence.put("encoderSuccess", it) }
                results.put(JSONObject(snapshot).put("codec", identity))
            }
            checkpoint("encoder-output", "$identity packets=${packets.size} payloadSha256=$payloadHash")
            return Encoded(name, packets)
        } catch (failure: Throwable) {
            primaryFailure = failure
            if (loopStartNs >= 0L && !progress.windowCaptured) {
                val loopEndNs = SystemClock.elapsedRealtimeNanos()
                progress.captureWindow(schedulerStart, callerSchedstat(callerTid), callerTid, loopStartNs, loopEndNs)
            }
            progress.snapshot { snapshot ->
                evidence.put("encoderFailure", JSONObject(snapshot).put("codec", identity))
                checkpoint("encoder-failure-progress", identity)
            }
            throw failure
        } finally {
            finishRecorderEncoder(primaryFailure) {
                if (started) {
                    checkpoint("encoder-stop-request", identity)
                    runCatching { encoder.stop() }.onFailure { checkpoint("encoder-stop-error", it.toString()) }
                }
                checkpoint("encoder-release-request", identity)
                encoder.release()
                checkpoint("encoder-released", identity)
            }
        }
    }

    /** scrcpy v4.0 sends only the OpusHead section of Android's AOPUSHDR config. */
    private fun opusHeader(bytes: ByteArray): ByteArray {
        check(bytes.size >= 16 && String(bytes, 0, 8, Charsets.US_ASCII) == "AOPUSHDR")
        val length = ByteBuffer.wrap(bytes, 8, 8).order(ByteOrder.nativeOrder()).long
        check(length in 19..(bytes.size - 16).toLong())
        return bytes.copyOfRange(16, 16 + length.toInt())
    }

    private fun pipeToMuxer(codec: ScrcpyAudioCodec, encoded: List<Packet>, file: File, mode: String): Outcome {
        val pipe = ParcelFileDescriptor.createPipe()
        val output = ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_CREATE or
            ParcelFileDescriptor.MODE_TRUNCATE or ParcelFileDescriptor.MODE_READ_WRITE)
        val outputFd = output.fileDescriptor
        val muxer = ScrcpyAudioMuxer(outputFd, "synthetic-${codec.cliKey}")
        val streamError = AtomicReference<String?>()
        val readerFailure = AtomicReference<Throwable?>()
        val writerFailure = AtomicReference<Throwable?>()
        val writerMayClose = CountDownLatch(1)
        val firstMedia = CountDownLatch(1)
        var mediaPackets = 0
        var terminalCallbacks = 0
        val bytes = ByteArrayOutputStream().also { sink ->
            DataOutputStream(sink).use { data ->
                val wireCodec = if (mode == "mismatch") {
                    if (codec == ScrcpyAudioCodec.AAC) ScrcpyAudioCodec.OPUS else ScrcpyAudioCodec.AAC
                } else codec
                data.writeInt(wireCodec.codecFourCC)
                val selected = if (mode == "empty") encoded.filter { it.config } else encoded
                for (packet in selected) {
                    data.writeLong(if (packet.config) 1L shl 62 else packet.pts)
                    data.writeInt(packet.bytes.size); data.write(packet.bytes)
                }
                if (mode == "truncated") data.writeByte(0)
            }
        }.toByteArray()
        val client = ScrcpyClient(pipe[0], codec, object : ScrcpyClient.AudioPacketListener {
            override fun onMetadataReceived(received: ScrcpyAudioCodec) {
                check(received == codec) { "Synthetic codec mismatch" }
                muxer.initialize(received)
            }
            override fun onAudioPacket(packet: ScrcpyClient.AudioPacket) {
                muxer.writePacket(packet, codec)
                if (!packet.isConfigPacket) { mediaPackets++; firstMedia.countDown() }
            }
            override fun onStreamEnd(error: String?) { terminalCallbacks++; streamError.set(error) }
        })
        val writer = Thread({
            try {
                ParcelFileDescriptor.AutoCloseOutputStream(pipe[1]).use {
                    it.write(bytes); it.flush()
                    if (mode == "valid") check(writerMayClose.await(10, TimeUnit.SECONDS)) { "Producer stop not signaled" }
                }
            } catch (failure: Throwable) { writerFailure.set(failure) }
        }, "SyntheticAudioWriter")
        val reader = Thread({ try { client.start() } catch (failure: Throwable) { readerFailure.set(failure) } }, "SyntheticAudioReader")
        try {
            writer.start(); reader.start()
            if (mode == "valid") {
                check(firstMedia.await(10, TimeUnit.SECONDS)) { "Reader did not receive synthetic media" }
                check(reader.isAlive) { "Reader ended before producer stop" }
                writerMayClose.countDown()
            }
            reader.join(10000); writer.join(10000)
            check(!reader.isAlive && !writer.isAlive) { "Pipe did not drain/stop" }
            readerFailure.get()?.let { throw it }
            // An early codec rejection may close the read end while the writer is still flushing.
            if (mode != "mismatch") writerFailure.get()?.let { throw it }
            check(terminalCallbacks == 1) { "Terminal callback count=$terminalCallbacks" }
            muxer.close(); muxer.close()
            return Outcome(streamError.get(), muxer.finalizedSuccessfully, mediaPackets)
        } finally {
            writerMayClose.countDown()
            runCatching { pipe[1].close() }; runCatching { client.close() }; runCatching { pipe[0].close() }
            reader.join(2000); writer.join(2000)
            runCatching { muxer.close() }; output.close()
            check(!reader.isAlive && !writer.isAlive) { "Synthetic media thread leaked" }
            check(!outputFd.valid()) { "Output descriptor remained open" }
        }
    }

    private fun decode(codec: ScrcpyAudioCodec, file: File): JSONObject {
        checkpoint("decode-file", "${file.name} mime=${codec.mimeType} bytes=${file.length()} sha256=${sha256(file)}")
        val extractor = MediaExtractor()
        var decoder: MediaCodec? = null
        var started = false
        var identity = "not-created"
        val progress = RecorderDecodeProgress()
        try {
            extractor.setDataSource(file.absolutePath)
            check(extractor.trackCount == 1)
            val format = extractor.getTrackFormat(0)
            check(format.getString(MediaFormat.KEY_MIME) == codec.mimeType)
            check(format.getInteger(MediaFormat.KEY_SAMPLE_RATE) == RATE)
            check(format.getInteger(MediaFormat.KEY_CHANNEL_COUNT) == CHANNELS)
            extractor.selectTrack(0)
            val timestamps = mutableListOf<Long>()
            while (extractor.sampleTime >= 0) {
                timestamps.add(extractor.sampleTime)
                if (!extractor.advance()) break
            }
            check(timestamps.size > 10)
            check(timestamps.zipWithNext().all { (a, b) -> b > a }) { "Non-monotonic container PTS: $timestamps" }
            val span = timestamps.last() - timestamps.first()
            check(span in 750_000L..1_250_000L) { "Queued capture timeline compressed: $span us" }
            extractor.seekTo(0, MediaExtractor.SEEK_TO_CLOSEST_SYNC)
            checkpoint("decoder-create-request", "${file.name} ${codec.mimeType}")
            val name: String
            val initTid = android.os.Process.myTid()
            progress.callerState("beforeCreate",
                { android.os.Process.getThreadPriority(initTid) },
                { ActivityManager.RunningAppProcessInfo().also { ActivityManager.getMyMemoryState(it) }.importance })
            val initWindowStart = SystemClock.elapsedRealtimeNanos()
            val initSchedStart = callerSchedstat(initTid)
            try {
                val createStart = SystemClock.elapsedRealtimeNanos()
                try { decoder = MediaCodec.createDecoderByType(codec.mimeType) }
                finally { progress.phase(0, createStart, SystemClock.elapsedRealtimeNanos(), decoder != null) }
                name = decoder.name
                identity = "$name/${System.identityHashCode(decoder)} ${codec.mimeType} ${file.name}"
                checkpoint("decoder-created", identity)
                format.setInteger(MediaFormat.KEY_PCM_ENCODING, AudioFormat.ENCODING_PCM_16BIT)
                checkpoint("decoder-configure-request", identity)
                val configureStart = SystemClock.elapsedRealtimeNanos()
                var configured = false
                try { decoder.configure(format, null, null, 0); configured = true }
                finally { progress.phase(1, configureStart, SystemClock.elapsedRealtimeNanos(), configured) }
                checkpoint("decoder-configured", identity)
                val startStart = SystemClock.elapsedRealtimeNanos()
                try { decoder.start(); started = true }
                finally { progress.phase(2, startStart, SystemClock.elapsedRealtimeNanos(), started) }
            } finally {
                // Includes intervening checkpoints/name lookup, unlike direct API brackets.
                // Diagnostics must never replace the original initialization exception.
                runCatching {
                    progress.initializationScheduler(initSchedStart, callerSchedstat(initTid), initTid,
                        SystemClock.elapsedRealtimeNanos() - initWindowStart)
                }
            }
            checkpoint("decoder-started", identity)
            var inputEnded = false
            var outputEnded = false
            var samples = 0L
            var square = 0.0
            var sine = 0.0
            var cosine = 0.0
            val info = MediaCodec.BufferInfo()
            val callerTid = android.os.Process.myTid()
            val schedWindowStart = SystemClock.elapsedRealtimeNanos()
            val schedStart = callerSchedstat(callerTid)
            val deadline = SystemClock.elapsedRealtime() + TIMEOUT_MS
            progress.deadlineMs = deadline
            progress.loopStartMs = SystemClock.elapsedRealtime()
            val callerThreadId = Thread.currentThread().id
            val loopWallStart = SystemClock.elapsedRealtimeNanos()
            val loopCpuStart = runCatching { Debug.threadCpuTimeNanos() }.getOrDefault(-1L)
            try {
                while (!outputEnded) {
                    val now = SystemClock.elapsedRealtime()
                    if (now >= deadline) progress.timeoutMs = now
                    check(now < deadline) { "Decoder timeout: $name" }
                    if (!inputEnded) {
                        val inputStart = SystemClock.elapsedRealtimeNanos()
                        val index = try { decoder.dequeueInputBuffer(10000) }
                            finally { progress.operation(0, inputStart, SystemClock.elapsedRealtimeNanos()) }
                        if (index < 0) progress.inputUnavailable++
                        if (index >= 0) {
                            val queueStart = SystemClock.elapsedRealtimeNanos()
                            try {
                                val bufferStart = SystemClock.elapsedRealtimeNanos()
                                val buffer = try { checkNotNull(decoder.getInputBuffer(index)) }
                                    finally { progress.sampleOperation(0, bufferStart, SystemClock.elapsedRealtimeNanos()) }
                                val readStart = SystemClock.elapsedRealtimeNanos()
                                val size = try { extractor.readSampleData(buffer, 0) }
                                    finally { progress.sampleOperation(1, readStart, SystemClock.elapsedRealtimeNanos()) }
                                if (size < 0) {
                                    val eosStart = SystemClock.elapsedRealtimeNanos()
                                    try { decoder.queueInputBuffer(index, 0, 0, 0, MediaCodec.BUFFER_FLAG_END_OF_STREAM) }
                                    finally { progress.sampleOperation(3, eosStart, SystemClock.elapsedRealtimeNanos()) }
                                    inputEnded = true
                                    progress.inputEos = true
                                    progress.inputEnded(SystemClock.elapsedRealtime())
                                } else {
                                    val ptsStart = SystemClock.elapsedRealtimeNanos()
                                    val pts = try { extractor.sampleTime }
                                        finally { progress.sampleOperation(2, ptsStart, SystemClock.elapsedRealtimeNanos()) }
                                    val submitStart = SystemClock.elapsedRealtimeNanos()
                                    try { decoder.queueInputBuffer(index, 0, size, pts, 0) }
                                    finally { progress.sampleOperation(3, submitStart, SystemClock.elapsedRealtimeNanos()) }
                                    progress.queuedInputs++; progress.queuedBytes += size
                                    progress.inputQueued(SystemClock.elapsedRealtime())
                                    val advanceStart = SystemClock.elapsedRealtimeNanos()
                                    try { extractor.advance() }
                                    finally { progress.sampleOperation(4, advanceStart, SystemClock.elapsedRealtimeNanos()) }
                                }
                            } finally { progress.operation(1, queueStart, SystemClock.elapsedRealtimeNanos()) }
                        }
                    }
                    val outputStart = SystemClock.elapsedRealtimeNanos()
                    val index = try { decoder.dequeueOutputBuffer(info, 10000) }
                        finally { progress.operation(2, outputStart, SystemClock.elapsedRealtimeNanos()) }
                    if (index == MediaCodec.INFO_TRY_AGAIN_LATER) progress.outputUnavailable++
                    if (index == MediaCodec.INFO_OUTPUT_BUFFERS_CHANGED) progress.bufferChanges++
                    if (index == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                        progress.formatChanges++
                        val decodedFormat = decoder.outputFormat
                        check(decodedFormat.getInteger(MediaFormat.KEY_CHANNEL_COUNT) == CHANNELS)
                        check(decodedFormat.getInteger(MediaFormat.KEY_SAMPLE_RATE) == RATE)
                        if (decodedFormat.containsKey(MediaFormat.KEY_PCM_ENCODING)) check(decodedFormat.getInteger(MediaFormat.KEY_PCM_ENCODING) == AudioFormat.ENCODING_PCM_16BIT)
                    } else if (index >= 0) {
                        progress.outputBuffers++
                        progress.outputReceived(SystemClock.elapsedRealtime())
                        progress.outputEos = info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0
                        val processingStart = SystemClock.elapsedRealtimeNanos()
                        try {
                            if (info.size > 0) {
                                val buffer = checkNotNull(decoder.getOutputBuffer(index)).duplicate().order(ByteOrder.LITTLE_ENDIAN)
                                buffer.position(info.offset); buffer.limit(info.offset + info.size)
                                check(info.size % (CHANNELS * 2) == 0)
                                while (buffer.remaining() >= CHANNELS * 2) {
                                    val value = buffer.short.toDouble(); buffer.short
                                    val angle = 2 * PI * 440 * samples / RATE
                                    square += value * value; sine += value * sin(angle); cosine += value * cos(angle)
                                    samples++
                                }
                            }
                            outputEnded = info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0
                        } finally {
                            progress.outputFrames = samples
                            progress.operation(3, processingStart, SystemClock.elapsedRealtimeNanos())
                            val releaseStart = SystemClock.elapsedRealtimeNanos()
                            try { decoder.releaseOutputBuffer(index, false) }
                            finally { progress.operation(4, releaseStart, SystemClock.elapsedRealtimeNanos()) }
                        }
                    }
                }
            } finally {
                val loopCpuEnd = runCatching { Debug.threadCpuTimeNanos() }.getOrDefault(-1L)
                progress.loopTiming(loopWallStart, SystemClock.elapsedRealtimeNanos(),
                    loopCpuStart, loopCpuEnd, callerThreadId)
                val schedEnd = callerSchedstat(callerTid)
                progress.scheduler(schedStart, schedEnd, callerTid,
                    SystemClock.elapsedRealtimeNanos() - schedWindowStart)
            }
            check(samples in 36_000L..62_400L) { "Decoded duration out of bounds: $samples" }
            val rms = sqrt(square / samples)
            val amplitude = 2 * sqrt(sine * sine + cosine * cosine) / samples
            check(rms > 500 && amplitude > 1000 && amplitude * amplitude / (2 * rms * rms) > 0.2) {
                "Synthetic tone not recovered: samples=$samples rms=$rms amplitude=$amplitude"
            }
            return JSONObject().put("decoder", name).put("containerSamples", timestamps.size)
                .put("timestampSpanUs", span).put("decodedFrames", samples).put("rms", rms).put("toneAmplitude", amplitude)
                .also { result ->
                    // Retain existing bounded observations on success too. No file I/O,
                    // new sampling or serialization inside either measured window.
                    progress.snapshot { result.put("decodeObservations", JSONObject(it)) }
                }
        } catch (failure: Throwable) {
            progress.callerState("onFailure",
                { android.os.Process.getThreadPriority(android.os.Process.myTid()) },
                { ActivityManager.RunningAppProcessInfo().also { ActivityManager.getMyMemoryState(it) }.importance })
            // One constant-size snapshot, outside the media loop; diagnostics cannot replace the cause.
            progress.snapshot { snapshot ->
                evidence.put("decoderFailure", JSONObject(snapshot).put("codec", identity).put("file", file.name))
            }
            throw failure
        } finally {
            if (started) {
                checkpoint("decoder-stop-request", identity)
                runCatching { decoder?.stop() }.onFailure { checkpoint("decoder-stop-error", it.toString()) }
            }
            checkpoint("decoder-release-request", identity)
            decoder?.release()
            checkpoint("decoder-released", identity)
            extractor.release()
        }
    }

    private fun checkNonSeekableAac() {
        val pipe = ParcelFileDescriptor.createPipe()
        val muxer = ScrcpyAudioMuxer(pipe[1].fileDescriptor, "synthetic-unseekable")
        try {
            check(runCatching { muxer.initialize(ScrcpyAudioCodec.AAC) }.isFailure) { "AAC accepted non-seekable pipe output" }
            muxer.close(); check(!muxer.finalizedSuccessfully)
        } finally { runCatching { muxer.close() }; pipe.forEach { it.close() } }
    }

    private fun sha256(file: File): String = MessageDigest.getInstance("SHA-256").digest(file.readBytes())
        .joinToString("") { "%02x".format(it) }
}

/** Constant-size synthetic decoder failure counters; no I/O or media data retained. */
internal class RecorderDecodeProgress {
    var queuedInputs = 0L
    var queuedBytes = 0L
    var inputEos = false
    var outputBuffers = 0L
    var outputFrames = 0L
    var outputEos = false
    var inputUnavailable = 0L
    var outputUnavailable = 0L
    var formatChanges = 0L
    var bufferChanges = 0L
    var loopStartMs = -1L
    var deadlineMs = -1L
    var timeoutMs = -1L
    private var firstInputMs = -1L
    private var lastInputMs = -1L
    private var inputEosMs = -1L
    private var firstOutputMs = -1L
    private var lastOutputMs = -1L
    private var lastProgressMs = -1L
    fun inputQueued(now: Long) {
        if (firstInputMs < 0) firstInputMs = now
        lastInputMs = now; lastProgressMs = now
    }
    fun inputEnded(now: Long) { inputEosMs = now; lastProgressMs = now }
    fun outputReceived(now: Long) {
        if (firstOutputMs < 0) firstOutputMs = now
        lastOutputMs = now; lastProgressMs = now
    }
    // Immediate Java API call brackets, excluding checkpoint I/O/name lookup.
    // These include scheduling/JNI overhead; they are not native watchdog timestamps.
    private val phaseStartNs = LongArray(3) { -1L }
    private val phaseEndNs = LongArray(3) { -1L }
    private val phaseReturned = BooleanArray(3)
    fun phase(index: Int, startNs: Long, endNs: Long, returned: Boolean) {
        phaseStartNs[index] = startNs; phaseEndNs[index] = endNs
        phaseReturned[index] = returned
    }
    companion object {
        fun parseSchedstat(text: String): LongArray? {
            if (text.length > 128) return null
            val fields = text.trim().split(Regex("\\s+"))
            if (fields.size != 3) return null
            val values = fields.map { it.toLongOrNull() ?: return null }
            if (values.any { it < 0 }) return null
            return values.toLongArray()
        }
    }
    private var scheduler: Map<String, Any> = mapOf("status" to "not-started")
    private var initScheduler: Map<String, Any> = mapOf("status" to "not-started")
    private val callerStates = mutableMapOf<String, Any>()
    fun callerState(stage: String, priority: () -> Int, importance: () -> Int) {
        runCatching {
            callerStates[stage] = mapOf(
                "threadPriority" to (runCatching(priority).getOrNull()?.takeIf { it in -20..19 } ?: "unavailable"),
                "processImportance" to (runCatching(importance).getOrNull()?.takeIf { it >= 0 } ?: "unavailable"))
        }
    }
    fun initializationScheduler(start: LongArray?, end: LongArray?, tid: Int, windowWallNs: Long) {
        runCatching { initScheduler = schedulerSnapshot(start, end, tid, windowWallNs) }
    }
    fun scheduler(start: LongArray?, end: LongArray?, tid: Int, windowWallNs: Long) {
        scheduler = schedulerSnapshot(start, end, tid, windowWallNs)
    }
    private fun schedulerSnapshot(start: LongArray?, end: LongArray?, tid: Int, windowWallNs: Long): Map<String, Any> =
        if (start == null || end == null || start.size != 3 || end.size != 3 || windowWallNs < 0 ||
            start.indices.any { start[it] < 0 || end[it] < start[it] }) {
            mapOf("status" to "unavailable", "callerTid" to tid)
        } else mapOf("status" to "observed", "callerTid" to tid,
            "cpuNs" to end[0] - start[0], "runqueueWaitNs" to end[1] - start[1],
            "timeslices" to end[2] - start[2], "windowWallNs" to windowWallNs)
    private val sampleTotalNs = LongArray(5)
    private val sampleMaxNs = LongArray(5)
    private val sampleCounts = LongArray(5)
    fun sampleOperation(index: Int, startNs: Long, endNs: Long) {
        val elapsed = (endNs - startNs).coerceAtLeast(0)
        sampleTotalNs[index] += elapsed
        sampleMaxNs[index] = maxOf(sampleMaxNs[index], elapsed)
        sampleCounts[index]++
    }
    private val totalNs = LongArray(5)
    private val maxNs = LongArray(5)
    private var loop: Map<String, Any> = mapOf("status" to "not-started")
    fun loopTiming(wallStart: Long, wallEnd: Long, cpuStart: Long, cpuEnd: Long, threadId: Long) {
        runCatching { loop = mapOf(
            "callerThreadId" to threadId,
            "wallNs" to if (wallStart >= 0 && wallEnd >= wallStart) wallEnd - wallStart else "unavailable",
            "callerCpuNs" to if (cpuStart >= 0 && cpuEnd >= cpuStart) cpuEnd - cpuStart else "unavailable"
        ) }
    }
    fun operation(index: Int, startNs: Long, endNs: Long) {
        val elapsed = (endNs - startNs).coerceAtLeast(0)
        totalNs[index] += elapsed
        maxNs[index] = maxOf(maxNs[index], elapsed)
    }
    fun snapshot(publish: (Map<String, Any>) -> Unit) {
        runCatching {
            val operations = listOf("inputDequeue", "sampleReadQueue", "outputDequeue", "pcmProcessing", "outputRelease")
            publish(mapOf(
                "queuedInputs" to queuedInputs, "queuedBytes" to queuedBytes, "inputEos" to inputEos,
                "outputBuffers" to outputBuffers, "outputFrames" to outputFrames, "outputEos" to outputEos,
                "inputUnavailable" to inputUnavailable, "outputUnavailable" to outputUnavailable,
                "loop" to loop, "callerScheduler" to scheduler,
                "initializationScheduler" to initScheduler, "callerStates" to callerStates.toMap(),
                "sampleOperations" to listOf("getInputBuffer", "readSampleData", "sampleTime", "queueInputBuffer", "advance").mapIndexed { index, name ->
                    mapOf("name" to name, "count" to sampleCounts[index],
                        "totalNs" to sampleTotalNs[index], "maxNs" to sampleMaxNs[index])
                },
                "initializationCalls" to listOf("create", "configure", "start").mapIndexed { index, name ->
                    mapOf("name" to name, "startElapsedNs" to phaseStartNs[index],
                        "endElapsedNs" to phaseEndNs[index], "returned" to phaseReturned[index])
                },
                "formatChanges" to formatChanges, "bufferChanges" to bufferChanges,
                // Same elapsedRealtime clock as lifecycle markers; -1 means not observed.
                // Progress means queued data/EOS or a received output, not format notifications.
                "timelineMs" to mapOf("loopStart" to loopStartMs, "deadline" to deadlineMs,
                    "firstInput" to firstInputMs, "lastInput" to lastInputMs, "inputEos" to inputEosMs,
                    "firstOutput" to firstOutputMs, "lastOutput" to lastOutputMs,
                    "lastProgress" to lastProgressMs, "timeout" to timeoutMs),
                "operations" to operations.mapIndexed { index, name ->
                    mapOf("name" to name, "totalNs" to totalNs[index], "maxNs" to maxNs[index])
                }
            ))
        }
    }
}

/** Bounded synthetic encoder progress. Never retains media or logs from the codec loop. */
internal class RecorderEncodeProgress {
    private var queuedInputs = 0L
    private var queuedFrames = 0L
    private var inputEos = false
    private var outputBuffers = 0L
    private var configPackets = 0L
    private var mediaPackets = 0L
    private var encodedBytes = 0L
    private var outputEos = false
    var inputUnavailable = 0L
    var outputUnavailable = 0L
    var formatChanges = 0L
    companion object {
        const val DEQUEUE_INPUT = 0
        const val ACQUIRE_INPUT = 1
        const val WRITE_PCM = 2
        const val QUEUE_INPUT = 3
        const val DEQUEUE_OUTPUT = 4
        const val COPY_OUTPUT = 5
        const val RELEASE_OUTPUT = 6
        private val names = listOf("inputDequeue", "inputAcquire", "pcmWrite", "inputQueue",
            "outputDequeue", "packetCopy", "outputRelease")
    }
    private val totalNs = LongArray(names.size)
    private val maxNs = LongArray(names.size)
    private val sampled = LongArray(names.size)
    private val cpuTotalNs = LongArray(names.size)
    private val cpuSamples = LongArray(names.size)
    fun operation(index: Int, startNs: Long, endNs: Long, cpuStartNs: Long = -1L, cpuEndNs: Long = -1L) {
        val elapsed = (endNs - startNs).coerceAtLeast(0)
        totalNs[index] += elapsed
        maxNs[index] = maxOf(maxNs[index], elapsed)
        sampled[index]++
        if (cpuStartNs >= 0 && cpuEndNs >= cpuStartNs) {
            cpuTotalNs[index] += cpuEndNs - cpuStartNs
            cpuSamples[index]++
        }
    }
    private var firstInputNs = -1L
    private var lastInputNs = -1L
    private var inputEosNs = -1L
    private var firstMediaNs = -1L
    private var lastMediaNs = -1L
    private var outputEosNs = -1L
    private var loopStartNs = -1L
    private var loopEndNs = -1L
    private var scheduler: Map<String, Any> = mapOf("status" to "not-started")
    val windowCaptured: Boolean get() = loopEndNs >= 0L

    fun captureWindow(start: LongArray?, end: LongArray?, tid: Int, startNs: Long, endNs: Long) {
        runCatching {
            loopStartNs = startNs
            loopEndNs = endNs
            scheduler = if (start == null || end == null || start.size != 3 || end.size != 3 ||
                startNs < 0L || endNs < startNs || start.indices.any { start[it] < 0 || end[it] < start[it] }) {
                mapOf("status" to "unavailable", "callerTid" to tid)
            } else mapOf("status" to "observed", "callerTid" to tid,
                "cpuNs" to end[0] - start[0], "runqueueWaitNs" to end[1] - start[1],
                "timeslices" to end[2] - start[2], "windowWallNs" to endNs - startNs)
        }
    }

    fun recordInput(frames: Int, nowNs: Long = -1L) {
        if (frames == 0) {
            inputEos = true
            inputEosNs = nowNs
        } else {
            queuedInputs++
            queuedFrames += frames
            if (firstInputNs < 0) firstInputNs = nowNs
            lastInputNs = nowNs
        }
    }
    fun recordOutput(size: Int, config: Boolean, eos: Boolean, nowNs: Long = -1L) {
        outputBuffers++
        if (size > 0) {
            if (config) configPackets++ else {
                mediaPackets++
                if (firstMediaNs < 0) firstMediaNs = nowNs
                lastMediaNs = nowNs
            }
            encodedBytes += size
        }
        if (eos) {
            outputEos = true
            outputEosNs = nowNs
        }
    }
    fun onFailure(publish: (Map<String, Any>) -> Unit) = snapshot(publish)

    fun snapshot(publish: (Map<String, Any>) -> Unit) {
        runCatching {
            publish(mapOf(
                "queuedInputs" to queuedInputs, "queuedFrames" to queuedFrames, "inputEos" to inputEos,
                "outputBuffers" to outputBuffers, "configPackets" to configPackets, "mediaPackets" to mediaPackets,
                "encodedBytes" to encodedBytes, "outputEos" to outputEos,
                "callerScheduler" to scheduler,
                "timelineElapsedNs" to mapOf("loopStart" to loopStartNs, "loopEnd" to loopEndNs,
                    "firstInput" to firstInputNs, "lastInput" to lastInputNs, "inputEos" to inputEosNs,
                    "firstMedia" to firstMediaNs, "lastMedia" to lastMediaNs, "outputEos" to outputEosNs),
                "inputUnavailable" to inputUnavailable, "outputUnavailable" to outputUnavailable, "formatChanges" to formatChanges,
                "operations" to names.mapIndexed { index, name ->
                    mapOf("name" to name, "totalNs" to totalNs[index], "maxNs" to maxNs[index],
                        "calls" to sampled[index], "cpuTotalNs" to cpuTotalNs[index], "cpuSamples" to cpuSamples[index])
                }
            ))
        }
    }
}

/** Cleanup must retain the original codec failure if release also fails. */
internal fun finishRecorderEncoder(primary: Throwable?, cleanup: () -> Unit) {
    try {
        cleanup()
    } catch (failure: Throwable) {
        if (primary == null) throw failure
        if (primary !== failure) primary.addSuppressed(failure)
    }
}
