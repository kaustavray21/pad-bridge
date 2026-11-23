package local.padbridge.client.audio

import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import android.util.Log
import local.padbridge.client.protocol.AudioSink

/**
 * Plays the PC's audio (PROTOCOL.md §7.3) on the tablet speakers. The track is created on
 * the first chunk and released after a few seconds without audio, so an idle PC holds no
 * audio resources on the tablet.
 */
class AudioPlayer : AudioSink {
    private val buffer = JitterBuffer(startBytes = START_MS * BYTES_PER_MS, maxBytes = MAX_MS * BYTES_PER_MS)
    @Volatile private var running = true
    private val thread = Thread(::loop, "padbridge-audio").apply {
        isDaemon = true
        start()
    }

    override fun onPcm(chunk: ByteArray) {
        if (chunk.size % BYTES_PER_FRAME == 0) buffer.offer(chunk)
    }

    fun close() {
        running = false
        thread.interrupt()
        thread.join(1000)
    }

    private fun loop() {
        var track: AudioTrack? = null
        var idleSince = System.nanoTime()
        try {
            while (running) {
                val chunk = buffer.take(100)
                if (chunk == null) {
                    if (track != null && System.nanoTime() - idleSince > IDLE_RELEASE_NS) {
                        track.release()
                        track = null
                    }
                    continue
                }
                idleSince = System.nanoTime()
                val t = track ?: newTrack().also { track = it }
                t.write(chunk, 0, chunk.size, AudioTrack.WRITE_BLOCKING)
            }
        } catch (e: InterruptedException) {
            // closing
        } catch (e: Exception) {
            Log.w(TAG, "audio playback failed", e)
        } finally {
            track?.release()
        }
    }

    private fun newTrack(): AudioTrack {
        val format = AudioFormat.Builder()
            .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
            .setSampleRate(RATE)
            .setChannelMask(AudioFormat.CHANNEL_OUT_STEREO)
            .build()
        val min = AudioTrack.getMinBufferSize(RATE, AudioFormat.CHANNEL_OUT_STEREO, AudioFormat.ENCODING_PCM_16BIT)
        return AudioTrack.Builder()
            .setAudioAttributes(
                AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_MEDIA)
                    .setContentType(AudioAttributes.CONTENT_TYPE_MUSIC)
                    .build(),
            )
            .setAudioFormat(format)
            .setBufferSizeInBytes(maxOf(min, TRACK_MS * BYTES_PER_MS))
            .setTransferMode(AudioTrack.MODE_STREAM)
            .setPerformanceMode(AudioTrack.PERFORMANCE_MODE_LOW_LATENCY)
            .build()
            .also {
                it.play()
                Log.i(TAG, "audio started, buffer ${it.bufferSizeInFrames / (RATE / 1000)} ms")
            }
    }

    private companion object {
        const val TAG = "PadBridge"
        const val RATE = 48_000
        const val BYTES_PER_FRAME = 4
        const val BYTES_PER_MS = RATE * BYTES_PER_FRAME / 1000
        const val START_MS = 40
        const val MAX_MS = 150
        const val TRACK_MS = 40
        const val IDLE_RELEASE_NS = 3_000_000_000L
    }
}
