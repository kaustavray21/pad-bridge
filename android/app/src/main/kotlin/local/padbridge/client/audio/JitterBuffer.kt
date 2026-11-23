package local.padbridge.client.audio

/**
 * PCM chunks waiting to play. Holds back playback until [startBytes] are queued (so small
 * delivery gaps do not stutter) and drops the oldest audio beyond [maxBytes] (so latency
 * cannot grow when the tablet's clock runs slower than the PC's). Thread-safe.
 */
class JitterBuffer(private val startBytes: Int, private val maxBytes: Int) {
    private val chunks = ArrayDeque<ByteArray>()
    private var queued = 0
    private var playing = false
    var dropped = 0L
        private set

    @Synchronized
    fun offer(chunk: ByteArray) {
        if (chunk.isEmpty()) return
        chunks.addLast(chunk)
        queued += chunk.size
        while (queued > maxBytes) {
            queued -= chunks.removeFirst().size
            dropped++
        }
        (this as Object).notifyAll()
    }

    /** The next chunk to play, or null after [timeoutMs] without enough audio. */
    @Synchronized
    fun take(timeoutMs: Long): ByteArray? {
        val deadline = System.nanoTime() + timeoutMs * 1_000_000
        while (true) {
            if (!playing && queued >= startBytes) playing = true
            if (playing && chunks.isNotEmpty()) {
                val chunk = chunks.removeFirst()
                queued -= chunk.size
                return chunk
            }
            if (chunks.isEmpty()) playing = false // ran dry: buffer up again before resuming
            val left = (deadline - System.nanoTime()) / 1_000_000
            if (left <= 0) return null
            (this as Object).wait(left)
        }
    }

    @Synchronized
    fun clear() {
        chunks.clear()
        queued = 0
        playing = false
    }
}
