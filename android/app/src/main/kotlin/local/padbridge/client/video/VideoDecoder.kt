package local.padbridge.client.video

import android.media.MediaCodec
import android.media.MediaFormat
import android.util.Log
import android.view.Surface
import java.util.concurrent.CountDownLatch
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit
import local.padbridge.client.protocol.AccessUnit
import local.padbridge.client.protocol.StreamConfig
import local.padbridge.client.protocol.VideoSink

/** Decoder statistics for the status overlay. */
data class DecoderStats(
    val decoded: Long,
    val fps: Double,
    val dropped: Long,
    val resets: Long,
    val running: Boolean,
    /** Frames rendered since the current stream/codec started; 0 means the surface may be stale. */
    val streamDecoded: Long = 0,
)

/**
 * Low-latency H.264 decoding onto a Surface with MediaCodec in synchronous mode on its own
 * thread. After any (re)configuration or error it drops delta frames until a keyframe and asks
 * the host for one via [requestKeyframe].
 */
class VideoDecoder(
    private val requestKeyframe: () -> Unit,
    private val onStats: (DecoderStats) -> Unit,
) : VideoSink {
    private val queue = LinkedBlockingQueue<AccessUnit>(QUEUE_CAPACITY)
    @Volatile private var surface: Surface? = null
    @Volatile private var config: StreamConfig? = null
    @Volatile private var running = true
    @Volatile private var reconfigure = true
    @Volatile private var releaseLatch: CountDownLatch? = null
    @Volatile private var flushRequested = false
    private var codec: MediaCodec? = null
    private var waitingForKey = true
    private var decoded = 0L
    private var streamDecoded = 0L
    private var dropped = 0L
    private var resets = 0L
    private val window = ArrayDeque<Long>()
    private var lastStats = 0L
    private val thread = Thread(::loop, "padbridge-decoder").apply { start() }

    /** Called on the UI thread; waits (max 1 s) until the codec has let go of the old surface. */
    fun setSurface(newSurface: Surface?) {
        val latch = CountDownLatch(1)
        releaseLatch = latch
        surface = newSurface
        reconfigure = true
        latch.await(1, TimeUnit.SECONDS)
    }

    override fun onStreamConfig(config: StreamConfig) {
        this.config = config
        queue.clear()
        reconfigure = true
    }

    override fun onAccessUnit(unit: AccessUnit) {
        val cfg = config ?: return
        if (unit.streamEpoch != cfg.streamEpoch) return
        // Nothing to show on (app in the background): drop quietly; a new surface resets the
        // codec and asks for a keyframe.
        if (surface == null) return
        if (!queue.offer(unit)) {
            // Far behind even with room for a whole replayed GOP: drop the backlog and
            // resume at the next keyframe. Requests are rate-limited by HostConnection.
            dropped += queue.size + 1L
            queue.clear()
            flushRequested = true
            if (unit.keyframe) queue.offer(unit) else requestKeyframe()
        }
    }

    fun close() {
        running = false
        thread.interrupt()
        thread.join(1000)
    }

    private fun loop() {
        val info = MediaCodec.BufferInfo()
        while (running) {
            try {
                if (reconfigure) reset()
                val c = codec
                if (c == null) {
                    Thread.sleep(20)
                    continue
                }
                if (flushRequested) {
                    flushRequested = false
                    waitingForKey = true
                }
                val unit = queue.poll(10, TimeUnit.MILLISECONDS)
                if (unit != null) feed(c, unit)
                drain(c, info)
            } catch (e: InterruptedException) {
                break
            } catch (e: Exception) {
                Log.w(TAG, "decoder error; resetting", e)
                resets++
                reconfigure = true
                requestKeyframe()
            }
        }
        release()
        releaseLatch?.countDown()
    }

    private fun reset() {
        reconfigure = false
        release()
        releaseLatch?.countDown()
        val s = surface
        val cfg = config
        if (s == null || cfg == null || !s.isValid) return
        val format = MediaFormat.createVideoFormat(MediaFormat.MIMETYPE_VIDEO_AVC, cfg.width, cfg.height).apply {
            setInteger(MediaFormat.KEY_LOW_LATENCY, 1)
            setInteger(MediaFormat.KEY_PRIORITY, 0) // realtime
        }
        codec = MediaCodec.createDecoderByType(MediaFormat.MIMETYPE_VIDEO_AVC).apply {
            configure(format, s, null, 0)
            start()
        }
        waitingForKey = true
        streamDecoded = 0
        requestKeyframe()
        Log.i(TAG, "decoder started ${cfg.width}x${cfg.height} epoch ${cfg.streamEpoch}")
    }

    private fun feed(c: MediaCodec, unit: AccessUnit) {
        if (waitingForKey && !unit.keyframe) {
            dropped++
            return
        }
        val index = c.dequeueInputBuffer(20_000)
        if (index < 0) {
            // Dropping a frame breaks every later frame that references it (smearing until
            // the next keyframe), so resume only at a keyframe.
            dropped++
            waitingForKey = true
            requestKeyframe()
            return
        }
        val buffer = c.getInputBuffer(index) ?: return
        if (unit.data.size > buffer.capacity()) {
            c.queueInputBuffer(index, 0, 0, 0, 0)
            dropped++
            waitingForKey = true
            requestKeyframe()
            return
        }
        buffer.clear()
        buffer.put(unit.data)
        val flags = if (unit.keyframe) MediaCodec.BUFFER_FLAG_KEY_FRAME else 0
        c.queueInputBuffer(index, 0, unit.data.size, unit.ptsUs, flags)
        if (unit.keyframe) waitingForKey = false
    }

    private fun drain(c: MediaCodec, info: MediaCodec.BufferInfo) {
        while (true) {
            val index = c.dequeueOutputBuffer(info, 0)
            if (index < 0) break
            c.releaseOutputBuffer(index, true)
            decoded++
            streamDecoded++
            window.addLast(System.nanoTime())
        }
        val now = System.nanoTime()
        while (window.isNotEmpty() && now - window.first() > 2_000_000_000L) window.removeFirst()
        if (now - lastStats > 500_000_000L) {
            lastStats = now
            onStats(DecoderStats(decoded, window.size / 2.0, dropped, resets, codec != null, streamDecoded))
        }
    }

    private fun release() {
        codec?.let {
            try {
                it.stop()
            } catch (e: Exception) {
                Log.w(TAG, "codec stop failed", e)
            }
            it.release()
        }
        codec = null
    }

    private companion object {
        const val TAG = "PadBridge"
        // A keyframe request replays the host's whole cached GOP (up to ~60 units at 30 fps,
        // 2 s keyframe interval) in one burst; the queue must hold it or every replay overflows.
        const val QUEUE_CAPACITY = 240
    }
}
