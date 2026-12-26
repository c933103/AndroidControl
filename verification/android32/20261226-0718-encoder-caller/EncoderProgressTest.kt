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
    fun recordInput(frames: Int) {
        if (frames == 0) inputEos = true else { queuedInputs++; queuedFrames += frames }
    }
    fun recordOutput(size: Int, config: Boolean, eos: Boolean) {
        outputBuffers++
        if (size > 0) {
            if (config) configPackets++ else mediaPackets++
            encodedBytes += size
        }
        if (eos) outputEos = true
    }
    private var callerScheduler: Map<String, Any> = mapOf("status" to "not-started")
    fun scheduler(start: LongArray?, end: LongArray?, tid: Int, windowWallNs: Long) {
        callerScheduler = if (start == null || end == null || start.size != 3 || end.size != 3 ||
            windowWallNs < 0 || start.indices.any { start[it] < 0 || end[it] < start[it] }) {
            mapOf("status" to "unavailable", "callerTid" to tid)
        } else mapOf("status" to "observed", "callerTid" to tid,
            "cpuNs" to end[0] - start[0], "runqueueWaitNs" to end[1] - start[1],
            "timeslices" to end[2] - start[2], "windowWallNs" to windowWallNs)
    }
    fun onFailure(publish: (Map<String, Any>) -> Unit) = snapshot(publish)
    fun snapshot(publish: (Map<String, Any>) -> Unit) {
        runCatching {
            publish(mapOf(
                "callerScheduler" to callerScheduler,
                "queuedInputs" to queuedInputs, "queuedFrames" to queuedFrames, "inputEos" to inputEos,
                "outputBuffers" to outputBuffers, "configPackets" to configPackets, "mediaPackets" to mediaPackets,
                "encodedBytes" to encodedBytes, "outputEos" to outputEos,
                "inputUnavailable" to inputUnavailable, "outputUnavailable" to outputUnavailable, "formatChanges" to formatChanges,
                "operations" to names.mapIndexed { index, name ->
                    mapOf("name" to name, "totalNs" to totalNs[index], "maxNs" to maxNs[index],
                        "calls" to sampled[index], "cpuTotalNs" to cpuTotalNs[index], "cpuSamples" to cpuSamples[index])
                }
            ))
        }
    }
}

fun main() {
    fun progressOf(p: RecorderEncodeProgress): Map<String,Any> {
        var v: Map<String,Any>? = null
        p.snapshot { v=it }
        return checkNotNull(v)
    }
    fun scheduler(p: RecorderEncodeProgress): Map<*,*> = progressOf(p)["callerScheduler"] as Map<*,*>
    val p=RecorderEncodeProgress()
    check(scheduler(p)["status"]=="not-started")
    p.scheduler(longArrayOf(10,20,30),longArrayOf(110,220,36),42,1000)
    val good=scheduler(p)
    check(good["status"]=="observed" && good["cpuNs"]==100L && good["runqueueWaitNs"]==200L && good["timeslices"]==6L && good["callerTid"]==42 && good["windowWallNs"]==1000L)
    p.scheduler(longArrayOf(10,20,30),longArrayOf(10,20,30),42,1000)
    check(scheduler(p)["status"]=="observed" && scheduler(p)["cpuNs"]==0L)
    for ((a,b,t) in listOf(
        Triple(null,longArrayOf(1,2,3),1L),
        Triple(longArrayOf(1,2,3),null,1L),
        Triple(longArrayOf(1,2),longArrayOf(1,2,3),1L),
        Triple(longArrayOf(1,2,3),longArrayOf(0,2,3),1L),
        Triple(longArrayOf(-1,2,3),longArrayOf(0,2,3),1L),
        Triple(longArrayOf(1,2,3),longArrayOf(1,2,3),-1L)
    )) {
        p.scheduler(a,b,42,t)
        check(scheduler(p)==mapOf("status" to "unavailable","callerTid" to 42))
    }
    p.recordInput(960); p.recordInput(0);p.recordOutput(100,false,true)
    p.operation(RecorderEncodeProgress.QUEUE_INPUT,10,30,2,5)
    val v=progressOf(p)
    check(v["queuedInputs"]==1L && v["queuedFrames"]==960L && v["inputEos"]==true && v["mediaPackets"]==1L && v["outputEos"]==true)
    val ops=v["operations"] as List<*>
    val queue=ops[3] as Map<*,*>
    check(queue["totalNs"]==20L && queue["cpuTotalNs"]==3L && queue["calls"]==1L)
    p.onFailure {check(it==v)}
    p.snapshot {error("diagnostics must not mask primary result")}
    println("12 encoder scheduler, counters, compatibility and failure-isolation controls passed")
}
