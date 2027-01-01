package local.padbridge.client.protocol

import java.io.ByteArrayOutputStream
import java.nio.ByteBuffer

/** Frame header and incremental decoder (PROTOCOL.md §2). */
enum class Channel(val id: Int, val maxPayload: Int) {
    CONTROL(0, 65_536),
    INPUT(1, 16_384),
    VIDEO(2, 65_536),
    AUDIO(3, 16_384), // protocol 1.1, only after audio.output is granted
    CAMERA(5, 65_536), // protocol 1.10, client -> host, only after video.camera is granted
    MIRROR(4, 65_536), // protocol 1.3, client -> host, only after video.mirror is granted
    ;

    /** Carries FIRST/LAST chunk flags (PROTOCOL.md §7.1). */
    val chunked: Boolean get() = this == VIDEO || this == MIRROR || this == CAMERA

    companion object {
        fun fromId(id: Int): Channel? = entries.firstOrNull { it.id == id }
    }
}

class Frame(val channel: Channel, val payload: ByteArray, val flags: Int = 0) {
    override fun equals(other: Any?): Boolean = other is Frame &&
        channel == other.channel && flags == other.flags && payload.contentEquals(other.payload)

    override fun hashCode(): Int = (channel.hashCode() * 31 + flags) * 31 + payload.contentHashCode()

    override fun toString(): String = "Frame($channel, flags=$flags, ${payload.size} bytes)"
}

object Framing {
    const val HEADER_SIZE = 12
    const val VERSION_MAJOR = 1
    const val FLAG_FIRST = 0x01
    const val FLAG_LAST = 0x02
    private const val MAGIC_0 = 'P'.code.toByte()
    private const val MAGIC_1 = 'B'.code.toByte()

    fun encode(frame: Frame): ByteArray {
        val size = frame.payload.size
        if (size > frame.channel.maxPayload) {
            throw ProtocolException("frame_too_large", "$size bytes on ${frame.channel}")
        }
        require(frame.flags in 0..0xFF) { "flags must fit in one byte" }
        require(frame.channel.chunked || frame.flags == 0) { "flags must be 0 on ${frame.channel}" }
        return ByteBuffer.allocate(HEADER_SIZE + size)
            .put(MAGIC_0).put(MAGIC_1)
            .put(VERSION_MAJOR.toByte())
            .put(frame.channel.id.toByte())
            .put(frame.flags.toByte())
            .put(0).put(0).put(0)
            .putInt(size)
            .put(frame.payload)
            .array()
    }

    internal fun parseHeader(h: ByteArray): Triple<Channel, Int, Int> {
        if (h[0] != MAGIC_0 || h[1] != MAGIC_1) throw ProtocolException("malformed_frame", "bad magic")
        val version = h[2].toInt() and 0xFF
        if (version != VERSION_MAJOR) {
            throw ProtocolException("version_unsupported", "frame version $version; supported 1")
        }
        val channelId = h[3].toInt() and 0xFF
        val channel = Channel.fromId(channelId)
            ?: throw ProtocolException("malformed_frame", "unknown channel $channelId")
        val length = ByteBuffer.wrap(h, 8, 4).int.toLong() and 0xFFFF_FFFFL
        if (length > channel.maxPayload) {
            throw ProtocolException("frame_too_large", "$length bytes on $channel")
        }
        return Triple(channel, h[4].toInt() and 0xFF, length.toInt())
    }
}

/** Accumulates stream bytes and returns complete frames. Not thread-safe. */
class FrameDecoder {
    private val buf = ByteArrayOutputStream()
    private var header: Triple<Channel, Int, Int>? = null
    private var pending = ByteArray(0)

    val buffered: Int get() = pending.size

    fun feed(data: ByteArray, offset: Int = 0, length: Int = data.size): List<Frame> {
        buf.reset()
        buf.write(pending, 0, pending.size)
        buf.write(data, offset, length)
        val bytes = buf.toByteArray()
        var pos = 0
        val frames = mutableListOf<Frame>()
        while (true) {
            val h = header ?: run {
                if (bytes.size - pos < Framing.HEADER_SIZE) null
                else Framing.parseHeader(bytes.copyOfRange(pos, pos + Framing.HEADER_SIZE)).also {
                    pos += Framing.HEADER_SIZE
                    header = it
                }
            } ?: break
            val (channel, flags, len) = h
            if (bytes.size - pos < len) break
            frames += Frame(channel, bytes.copyOfRange(pos, pos + len), flags)
            pos += len
            header = null
        }
        pending = bytes.copyOfRange(pos, bytes.size)
        return frames
    }
}
