package local.padbridge.client.mirror

import android.hardware.display.DisplayManager
import android.hardware.display.VirtualDisplay
import android.media.MediaCodec
import android.media.MediaCodecInfo
import android.media.MediaFormat
import android.media.projection.MediaProjection
import android.os.Bundle
import android.os.Handler
import android.os.HandlerThread
import android.util.Log
import android.view.Surface
import local.padbridge.client.protocol.AccessUnit
import org.json.JSONObject

/** Mirror quality presets (plan D3: Balanced is the default). */
enum class MirrorQuality(val label: String, val longEdge: Int?, val fps: Int, val bitrate: Int) {
    BALANCED("Balanced · 1080p 30 fps", 1920, 30, 8_000_000),
    SMOOTH("Smooth · 1080p 60 fps", 1920, 60, 12_000_000),
    SHARP("Sharp · full resolution 30 fps", null, 30, 16_000_000),
    ;

    /** Encoded size for a screen of [w]x[h]: the long edge capped, even sides of at most 4096. */
    fun size(w: Int, h: Int): Pair<Int, Int> {
        val scale = longEdge?.let { minOf(1.0, it.toDouble() / maxOf(w, h)) } ?: 1.0
        fun even(v: Double) = (Math.round(v / 2) * 2).toInt().coerceIn(16, 4096)
        return even(w * scale) to even(h * scale)
    }
}

/**
 * Captures this tablet's screen and sends it to the PC (PROTOCOL.md §7.5):
 * MediaProjection → VirtualDisplay → MediaCodec H.264 (surface input) → [sink].
 *
 * Each (re)configuration (start, rotation, a resized single-app capture) is a new stream
 * epoch announced by `mirror_start` before its first frame. All work happens on one handler
 * thread. [onEnded] is called once when the projection stops for any reason.
 */
class MirrorSession(
    private val projection: MediaProjection,
    display: String,
    private val quality: MirrorQuality,
    private val densityDpi: Int,
    /** Sends a control message (mirror_start/mirror_stop) in order with the units. */
    private val control: (JSONObject) -> Unit,
    /** Sends an access unit; false when it was dropped (backlog), so a keyframe is made. */
    private val sink: (AccessUnit) -> Boolean,
    private val onEnded: (String) -> Unit,
) {
    /** The PC display (connector id) currently showing the mirror. */
    @Volatile var display: String = display
        private set
    private val thread = HandlerThread("padbridge-mirror").apply { start() }
    private val handler = Handler(thread.looper)
    private var codec: MediaCodec? = null
    private var inputSurface: Surface? = null
    private var virtualDisplay: VirtualDisplay? = null
    private var epoch = 0L
    private var width = 0
    private var height = 0
    @Volatile private var ended = false
    val running: Boolean get() = !ended
    var framesSent = 0L
        private set
    /** Units since the last keyframe (with the codec config), replayed on a still screen. */
    private val gop = Gop()
    private var lastOutputNs = 0L

    private val projectionCallback = object : MediaProjection.Callback() {
        override fun onStop() {
            // Android's own "stop sharing", or the projection was revoked.
            handler.post { end("stopped on the tablet") }
        }

        override fun onCapturedContentResize(width: Int, height: Int) {
            // Single-app capture: follow the app window's size.
            handler.post { configure(width, height) }
        }
    }

    fun start(screenWidth: Int, screenHeight: Int) {
        projection.registerCallback(projectionCallback, handler)
        handler.post { configure(screenWidth, screenHeight) }
    }

    /** Rotation or another size: restart the encoder at the new size as a new epoch. */
    fun resize(screenWidth: Int, screenHeight: Int) = handler.post { configure(screenWidth, screenHeight) }

    /** Show the mirror on another PC display: same capture, new epoch for the new window. */
    fun switchDisplay(id: String) = handler.post {
        if (ended || id == display) return@post
        display = id
        val (w, h) = width to height
        width = 0 // forces a new epoch and mirror_start
        configure(w, h)
    }

    /**
     * The PC needs a keyframe (new viewer, lost frames). The encoder only produces frames
     * when the screen changes, so on a still screen the cached GOP is sent again instead:
     * it decodes to exactly the picture on screen now.
     */
    fun requestKeyframe() = handler.post {
        val asked = System.nanoTime()
        codec?.setParameters(Bundle().apply { putInt(MediaCodec.PARAMETER_KEY_REQUEST_SYNC_FRAME, 0) })
        handler.postDelayed({
            if (!ended && lastOutputNs < asked) gop.units().forEach { sink(it) }
        }, STILL_SCREEN_MS)
    }

    /** Ends the mirror (from the menu, the notification, or the host). Safe to call twice. */
    fun stop(reason: String) {
        handler.post { end(reason) }
    }

    private fun configure(screenWidth: Int, screenHeight: Int) {
        if (ended || screenWidth <= 0 || screenHeight <= 0) return
        val (w, h) = quality.size(screenWidth, screenHeight)
        if (w == width && h == height && codec != null) return
        virtualDisplay?.surface = null // never draw into a surface that is being released
        releaseCodec()
        width = w
        height = h
        epoch += 1
        gop.clear()
        val format = MediaFormat.createVideoFormat(MediaFormat.MIMETYPE_VIDEO_AVC, w, h).apply {
            setInteger(MediaFormat.KEY_COLOR_FORMAT, MediaCodecInfo.CodecCapabilities.COLOR_FormatSurface)
            setInteger(MediaFormat.KEY_BIT_RATE, quality.bitrate)
            setInteger(MediaFormat.KEY_BITRATE_MODE, MediaCodecInfo.EncoderCapabilities.BITRATE_MODE_CBR)
            setInteger(MediaFormat.KEY_FRAME_RATE, quality.fps)
            setInteger(MediaFormat.KEY_I_FRAME_INTERVAL, 2)
            // A still screen produces no frames. Some encoders repeat the last one when asked;
            // the Pad Go's does not, so requestKeyframe also replays the cached GOP.
            setLong(MediaFormat.KEY_REPEAT_PREVIOUS_FRAME_AFTER, 250_000)
            setInteger(MediaFormat.KEY_PRIORITY, 0) // realtime
            setInteger(MediaFormat.KEY_PROFILE, MediaCodecInfo.CodecProfileLevel.AVCProfileHigh)
            setInteger(MediaFormat.KEY_LEVEL, MediaCodecInfo.CodecProfileLevel.AVCLevel42)
        }
        val encoder = try {
            MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_VIDEO_AVC).also { c ->
                try {
                    c.configure(format, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE)
                } catch (e: Exception) {
                    // Some encoders refuse High profile at this size: let them choose.
                    format.removeKey(MediaFormat.KEY_PROFILE)
                    format.removeKey(MediaFormat.KEY_LEVEL)
                    c.reset()
                    c.configure(format, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE)
                }
            }
        } catch (e: Exception) {
            Log.e(TAG, "encoder setup failed", e)
            end("the tablet's video encoder failed")
            return
        }
        val surface = encoder.createInputSurface()
        encoder.setCallback(EncoderCallback(epoch), handler)
        control(
            JSONObject().put("type", "mirror_start").put("display", display).put("stream_epoch", epoch)
                .put("codec", "h264").put("width", w).put("height", h).put("fps", quality.fps),
        )
        encoder.start()
        codec = encoder
        inputSurface = surface
        val vd = virtualDisplay
        if (vd == null) {
            virtualDisplay = projection.createVirtualDisplay(
                "PadBridge mirror", w, h, densityDpi, DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR, surface, null, handler,
            )
        } else {
            vd.resize(w, h, densityDpi)
            vd.surface = surface
        }
        Log.i(TAG, "mirror to $display: ${w}x$h@${quality.fps} epoch $epoch")
    }

    private inner class EncoderCallback(private val forEpoch: Long) : MediaCodec.Callback() {
        override fun onInputBufferAvailable(codec: MediaCodec, index: Int) = Unit // surface input

        override fun onOutputBufferAvailable(codec: MediaCodec, index: Int, info: MediaCodec.BufferInfo) {
            if (codec !== this@MirrorSession.codec || forEpoch != epoch) return
            try {
                val buffer = codec.getOutputBuffer(index)
                if (buffer != null && info.size > 0) {
                    val data = ByteArray(info.size)
                    buffer.position(info.offset)
                    buffer.get(data)
                    val config = info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG != 0
                    val key = info.flags and MediaCodec.BUFFER_FLAG_KEY_FRAME != 0
                    val unit = AccessUnit(epoch, info.presentationTimeUs, data, keyframe = key && !config, configOnly = config)
                    lastOutputNs = System.nanoTime()
                    if (!gop.add(unit)) requestKeyframe() // GOP grew too long to replay
                    if (sink(unit)) framesSent++ else if (!key && !config) requestKeyframe()
                }
                codec.releaseOutputBuffer(index, false)
            } catch (e: IllegalStateException) {
                // Codec released during reconfiguration.
            }
        }

        override fun onError(codec: MediaCodec, e: MediaCodec.CodecException) {
            Log.e(TAG, "encoder error", e)
            if (codec === this@MirrorSession.codec) end("the tablet's video encoder failed")
        }

        override fun onOutputFormatChanged(codec: MediaCodec, format: MediaFormat) = Unit
    }

    private fun releaseCodec() {
        val c = codec
        codec = null
        try {
            c?.stop()
        } catch (e: Exception) {
            // Already stopped or in error.
        }
        c?.release()
        inputSurface?.release()
        inputSurface = null
    }

    private fun end(reason: String) {
        if (ended) return
        ended = true
        control(JSONObject().put("type", "mirror_stop").put("reason", reason.take(128)))
        virtualDisplay?.release()
        virtualDisplay = null
        releaseCodec()
        projection.unregisterCallback(projectionCallback)
        projection.stop()
        thread.quitSafely()
        Log.i(TAG, "mirror ended: $reason")
        onEnded(reason)
    }

    private companion object {
        const val TAG = "PadBridgeMirror"
        const val STILL_SCREEN_MS = 300L
    }
}

/** The codec config and the units since the last keyframe of one stream. Not thread-safe. */
class Gop(private val maxUnits: Int = 240) {
    private var config: AccessUnit? = null
    private val units = ArrayList<AccessUnit>()

    /** False when the GOP is too long to keep (it is dropped until the next keyframe). */
    fun add(unit: AccessUnit): Boolean {
        when {
            unit.configOnly -> config = unit
            unit.keyframe -> { units.clear(); units += unit }
            units.isEmpty() -> return true // waiting for a keyframe
            units.size >= maxUnits -> { units.clear(); return false }
            else -> units += unit
        }
        return true
    }

    /** What a decoder needs to show the latest frame: config, keyframe, then deltas. */
    fun units(): List<AccessUnit> = if (units.isEmpty()) emptyList() else listOfNotNull(config) + units

    fun clear() {
        config = null
        units.clear()
    }
}
