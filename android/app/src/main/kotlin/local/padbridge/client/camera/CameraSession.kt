package local.padbridge.client.camera

import android.annotation.SuppressLint
import android.content.Context
import android.hardware.camera2.CameraCaptureSession
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraDevice
import android.hardware.camera2.CameraManager
import android.hardware.camera2.CaptureRequest
import android.hardware.camera2.params.OutputConfiguration
import android.hardware.camera2.params.SessionConfiguration
import android.media.MediaCodec
import android.media.MediaCodecInfo
import android.media.MediaFormat
import android.os.Bundle
import android.os.Handler
import android.os.HandlerThread
import android.util.Log
import android.util.Size
import android.view.Surface
import local.padbridge.client.protocol.AccessUnit
import local.padbridge.client.protocol.MirrorStatus
import org.json.JSONObject

/** How far clockwise the PC turns the picture: a [sensor] mounted at that angle, a screen turned by [display]. */
fun uprightRotation(sensor: Int, display: Int, front: Boolean): Int = Math.floorMod(if (front) sensor + display else sensor - display, 360)

/** 720p if the camera has it, or else the wide size nearest to it that is not larger than 1080p. */
fun cameraSize(sizes: List<Pair<Int, Int>>): Pair<Int, Int>? =
    sizes.filter { (w, h) -> w <= 1920 && h <= 1088 && w % 2 == 0 && h % 2 == 0 }
        .minByOrNull { (w, h) -> Math.abs(w * h - 1280 * 720) + if (w * 9 == h * 16) 0 else 1_000_000 }

/** Whether the PC ended the camera that was announced with [firstEpoch] or later, and not one before it. */
fun endsCamera(pc: MirrorStatus?, firstEpoch: Long): Boolean = pc != null && pc.ended && pc.epoch >= firstEpoch

/**
 * Sends this device's camera to the PC (PROTOCOL.md §7.10): Camera2 → MediaCodec H.264 → [sink].
 * All sessions work on one thread, so one is closed before the next opens its camera; [onEnded] is called once, with a reason if it was not [stop].
 */
class CameraSession(
    context: Context,
    val front: Boolean,
    private val control: (JSONObject) -> Unit,
    private val sink: (AccessUnit) -> Boolean,
    private val onEnded: (String?) -> Unit,
) {
    private val manager = context.getSystemService(CameraManager::class.java)
    private val handler get() = worker
    private var device: CameraDevice? = null
    private var codec: MediaCodec? = null
    private var surface: Surface? = null
    private var size = Size(0, 0)
    private var sensor = 0
    private var rotation = -1
    private var ended = false
    private var ownEpoch = 0L

    /** Of this session's first camera_start; what the PC says about an earlier one is not about this. */
    @Volatile var firstEpoch = Long.MAX_VALUE
        private set

    fun start(displayRotation: Int) {
        handler.post {
            try {
                open(displayRotation)
            } catch (e: Exception) { // CameraAccessException, a camera in use, a codec that refuses
                Log.e(TAG, "camera failed", e)
                end("The camera could not be started")
            }
        }
    }

    /** The screen was turned: the PC turns the picture the other way. */
    fun turned(displayRotation: Int) {
        handler.post {
            val next = uprightRotation(sensor, displayRotation, front)
            if (!ended && codec != null && next != rotation) {
                rotation = next
                announce()
                requestKeyframe()
            }
        }
    }

    fun requestKeyframe() {
        handler.post { codec?.setParameters(Bundle().apply { putInt(MediaCodec.PARAMETER_KEY_REQUEST_SYNC_FRAME, 0) }) }
    }

    fun stop() {
        handler.post { end(null) }
    }

    @SuppressLint("MissingPermission") // the activity asks before it starts a session
    private fun open(displayRotation: Int) {
        val facing = if (front) CameraCharacteristics.LENS_FACING_FRONT else CameraCharacteristics.LENS_FACING_BACK
        val id = manager.cameraIdList.firstOrNull { manager.getCameraCharacteristics(it).get(CameraCharacteristics.LENS_FACING) == facing }
            ?: return end("This device has no such camera")
        val about = manager.getCameraCharacteristics(id)
        val sizes = about.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP)?.getOutputSizes(MediaCodec::class.java).orEmpty()
        val (w, h) = cameraSize(sizes.map { it.width to it.height }) ?: return end("The camera has no usable size")
        size = Size(w, h)
        sensor = about.get(CameraCharacteristics.SENSOR_ORIENTATION) ?: 0
        rotation = uprightRotation(sensor, displayRotation, front)
        val rates = about.get(CameraCharacteristics.CONTROL_AE_AVAILABLE_TARGET_FPS_RANGES).orEmpty()
        val rate = rates.filter { it.upper == FPS }.maxByOrNull { it.lower } // smooth in a dim room too
        val encoder = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_VIDEO_AVC)
        codec = encoder
        encoder.setCallback(Output(), handler)
        encoder.configure(
            MediaFormat.createVideoFormat(MediaFormat.MIMETYPE_VIDEO_AVC, w, h).apply {
                setInteger(MediaFormat.KEY_COLOR_FORMAT, MediaCodecInfo.CodecCapabilities.COLOR_FormatSurface)
                setInteger(MediaFormat.KEY_BIT_RATE, BITRATE)
                setInteger(MediaFormat.KEY_FRAME_RATE, FPS)
                setInteger(MediaFormat.KEY_I_FRAME_INTERVAL, 2)
                setInteger(MediaFormat.KEY_PRIORITY, 0)
            },
            null, null, MediaCodec.CONFIGURE_FLAG_ENCODE,
        )
        val target = encoder.createInputSurface()
        surface = target
        announce()
        encoder.start()
        manager.openCamera(id, { handler.post(it) }, object : CameraDevice.StateCallback() {
            override fun onOpened(camera: CameraDevice) {
                if (ended) return camera.close()
                device = camera
                val request = camera.createCaptureRequest(CameraDevice.TEMPLATE_RECORD).apply {
                    addTarget(target)
                    if (rate != null) set(CaptureRequest.CONTROL_AE_TARGET_FPS_RANGE, rate)
                }.build()
                camera.createCaptureSession(
                    SessionConfiguration(
                        SessionConfiguration.SESSION_REGULAR, listOf(OutputConfiguration(target)), { handler.post(it) },
                        object : CameraCaptureSession.StateCallback() {
                            override fun onConfigured(session: CameraCaptureSession) {
                                if (ended) return
                                try {
                                    session.setRepeatingRequest(request, null, handler)
                                } catch (e: Exception) { // closed in between
                                    end("The camera could not be started")
                                }
                            }

                            override fun onConfigureFailed(session: CameraCaptureSession) = end("The camera could not be started")
                        },
                    ),
                )
            }

            override fun onDisconnected(camera: CameraDevice) = end("Another app took the camera")
            override fun onError(camera: CameraDevice, error: Int) = end("The camera failed ($error)")
        })
    }

    private fun announce() {
        ownEpoch = ++epoch
        if (firstEpoch == Long.MAX_VALUE) firstEpoch = ownEpoch
        control(
            JSONObject().put("type", "camera_start").put("stream_epoch", ownEpoch).put("codec", "h264")
                .put("width", size.width).put("height", size.height).put("fps", FPS).put("rotation", rotation),
        )
        config?.let { sink(AccessUnit(ownEpoch, it.ptsUs, it.data, keyframe = false, configOnly = true)) }
    }

    private var config: AccessUnit? = null

    private inner class Output : MediaCodec.Callback() {
        override fun onInputBufferAvailable(codec: MediaCodec, index: Int) = Unit // surface input

        override fun onOutputBufferAvailable(codec: MediaCodec, index: Int, info: MediaCodec.BufferInfo) {
            if (ended) return
            val buffer = codec.getOutputBuffer(index)
            if (buffer != null && info.size > 0) {
                val data = ByteArray(info.size)
                buffer.position(info.offset)
                buffer.get(data)
                val setup = info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG != 0
                val key = !setup && info.flags and MediaCodec.BUFFER_FLAG_KEY_FRAME != 0
                val unit = AccessUnit(ownEpoch, info.presentationTimeUs, data, keyframe = key, configOnly = setup)
                if (setup) config = unit
                if (!sink(unit) && !key && !setup) requestKeyframe()
            }
            codec.releaseOutputBuffer(index, false)
        }

        override fun onError(codec: MediaCodec, e: MediaCodec.CodecException) = end("The video encoder failed")
        override fun onOutputFormatChanged(codec: MediaCodec, format: MediaFormat) = Unit
    }

    private fun end(reason: String?) {
        if (ended) return
        ended = true
        device?.close()
        try {
            codec?.stop()
        } catch (e: IllegalStateException) {
            // Never started, or already in error.
        }
        codec?.release()
        surface?.release()
        if (ownEpoch > 0) {
            control(JSONObject().put("type", "camera_stop").put("stream_epoch", ownEpoch).put("reason", (reason ?: "user").take(128)))
        }
        onEnded(reason)
    }

    private companion object {
        const val TAG = "PadBridgeCamera"
        const val FPS = 30
        const val BITRATE = 5_000_000

        val worker by lazy { Handler(HandlerThread("padbridge-camera").apply { start() }.looper) }

        /** Grows over all sessions, so the PC never mixes up two of them. Only on [worker]. */
        var epoch = 0L
    }
}
