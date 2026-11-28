package local.padbridge.client.protocol

import java.io.ByteArrayOutputStream
import java.nio.ByteBuffer

/** One H.264 access unit (PROTOCOL.md §7). */
class AccessUnit(
    val streamEpoch: Long,
    val ptsUs: Long,
    val data: ByteArray,
    val keyframe: Boolean,
    val configOnly: Boolean,
)

/** Splits one access unit into chunks of at most 64 KiB (§7.1); the mirror (§7.5) sends these. */
object Chunker {
    fun chunk(unit: AccessUnit, channel: Channel = Channel.MIRROR, maxChunk: Int = channel.maxPayload): List<Frame> {
        require(channel.chunked) { "$channel does not carry chunks" }
        require(unit.data.isNotEmpty()) { "empty access unit" }
        require(unit.data.size <= Reassembler.MAX_AU_SIZE) { "access unit too large" }
        val head = ByteBuffer.allocate(Reassembler.SUBHEADER_SIZE)
            .putInt(unit.streamEpoch.toInt())
            .putLong(unit.ptsUs)
            .put(((if (unit.keyframe) Reassembler.FRAME_KEY else 0) or (if (unit.configOnly) Reassembler.FRAME_CONFIG else 0)).toByte())
            .put(0).put(0).put(0)
            .putInt(unit.data.size)
            .array()
        val frames = mutableListOf<Frame>()
        val firstRoom = maxChunk - Reassembler.SUBHEADER_SIZE
        var pos = minOf(firstRoom, unit.data.size)
        frames += Frame(channel, head + unit.data.copyOfRange(0, pos))
        while (pos < unit.data.size) {
            val end = minOf(pos + maxChunk, unit.data.size)
            frames += Frame(channel, unit.data.copyOfRange(pos, end))
            pos = end
        }
        return frames.mapIndexed { i, f ->
            val flags = (if (i == 0) Framing.FLAG_FIRST else 0) or (if (i == frames.lastIndex) Framing.FLAG_LAST else 0)
            Frame(f.channel, f.payload, flags)
        }
    }
}

/** Rebuilds access units from video chunks, discarding broken ones (§7.1). Not thread-safe. */
class Reassembler(private val channel: Channel = Channel.VIDEO) {
    private var epoch = 0L
    private var pts = 0L
    private var flags = 0
    private var size = -1
    private val parts = ByteArrayOutputStream()
    var discarded = 0
        private set

    fun push(frame: Frame): AccessUnit? {
        require(frame.channel == channel) { "not a $channel frame" }
        var payload = frame.payload
        var offset = 0
        if (frame.flags and Framing.FLAG_FIRST != 0) {
            if (size >= 0) discarded++
            if (payload.size < SUBHEADER_SIZE) {
                throw ProtocolException("malformed_frame", "video chunk shorter than sub-header")
            }
            val b = ByteBuffer.wrap(payload, 0, SUBHEADER_SIZE)
            epoch = b.int.toLong() and 0xFFFF_FFFFL
            pts = b.long
            flags = b.get().toInt() and 0xFF
            b.position(16)
            val declared = b.int.toLong() and 0xFFFF_FFFFL
            if (declared == 0L || declared > MAX_AU_SIZE) {
                throw ProtocolException("malformed_frame", "bad au_size $declared")
            }
            size = declared.toInt()
            parts.reset()
            offset = SUBHEADER_SIZE
        } else if (size < 0) {
            discarded++
            return null
        }
        parts.write(payload, offset, payload.size - offset)
        if (parts.size() > size) {
            discarded++
            size = -1
            return null
        }
        if (frame.flags and Framing.FLAG_LAST == 0) return null
        val complete = parts.size() == size
        size = -1
        if (!complete) {
            discarded++
            return null
        }
        return AccessUnit(epoch, pts, parts.toByteArray(), flags and FRAME_KEY != 0, flags and FRAME_CONFIG != 0)
    }

    companion object {
        const val SUBHEADER_SIZE = 20
        const val FRAME_KEY = 0x01
        const val FRAME_CONFIG = 0x02
        const val MAX_AU_SIZE = 8L * 1024 * 1024
    }
}

/** Parsed `stream_config` message. */
data class StreamConfig(val streamEpoch: Long, val width: Int, val height: Int, val fps: Int, val encoder: String) {
    companion object {
        fun fromMessage(m: org.json.JSONObject): StreamConfig {
            val width = m.optInt("width", 0)
            val height = m.optInt("height", 0)
            if (m.optString("codec") != "h264" || width <= 0 || height <= 0) {
                throw ProtocolException("invalid_message", "unsupported stream_config")
            }
            return StreamConfig(m.optLong("stream_epoch"), width, height, m.optInt("fps", 30), m.optString("encoder"))
        }
    }
}

/** Receives 48 kHz S16LE stereo PCM chunks from [HostConnection] on its connection thread. */
fun interface AudioSink {
    fun onPcm(chunk: ByteArray)
}

/** Receives video from [HostConnection] on its connection thread. */
interface VideoSink {
    fun onStreamConfig(config: StreamConfig)
    fun onAccessUnit(unit: AccessUnit)
}
