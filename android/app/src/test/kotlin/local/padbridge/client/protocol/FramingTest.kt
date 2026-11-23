package local.padbridge.client.protocol

import local.padbridge.client.protocol.Vectors.hex
import local.padbridge.client.protocol.Vectors.toHex
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class FramingTest {
    private fun each(key: String, block: (JSONObject) -> Unit) {
        val arr = Vectors.framing.getJSONArray(key)
        assertTrue("no vectors for $key", arr.length() > 0)
        for (i in 0 until arr.length()) block(arr.getJSONObject(i))
    }

    private fun frameOf(v: JSONObject) =
        Frame(Channel.fromId(v.getInt("channel"))!!, hex(v.getString("payload_hex")), v.getInt("flags"))

    @Test
    fun encodeMatchesSharedVectors() = each("frames") { v ->
        assertEquals(v.getString("name"), v.getString("encoded_hex"), Framing.encode(frameOf(v)).toHex())
    }

    @Test
    fun decodeByteByByteMatchesSharedVectors() = each("frames") { v ->
        val decoder = FrameDecoder()
        val out = hex(v.getString("encoded_hex")).flatMap { decoder.feed(byteArrayOf(it)) }
        assertEquals(v.getString("name"), listOf(frameOf(v)), out)
        assertEquals(0, decoder.buffered)
    }

    @Test
    fun decodeErrorsMatchSharedVectors() = each("decode_errors") { v ->
        val e = assertThrows(ProtocolException::class.java) { FrameDecoder().feed(hex(v.getString("bytes_hex"))) }
        assertEquals(v.getString("name"), v.getString("code"), e.code)
        assertTrue(e.fatal)
    }

    @Test
    fun decodeEdgeCasesMatchSharedVectors() = each("decode_ok_edge") { v ->
        assertEquals(v.getString("name"), v.getInt("complete_frames"), FrameDecoder().feed(hex(v.getString("bytes_hex"))).size)
    }

    @Test
    fun manyFramesSplitAcrossReads() {
        val stream = (0 until 50).flatMap { Framing.encode(Frame(Channel.CONTROL, "{\"n\":$it}".toByteArray())).toList() }
            .toByteArray()
        val d = FrameDecoder()
        val out = d.feed(stream, 0, 7) + d.feed(stream, 7, 293) + d.feed(stream, 300, stream.size - 300)
        assertEquals((0 until 50).toList(), out.map { JSONObject(String(it.payload)).getInt("n") })
    }

    @Test
    fun maxPayloadRoundTripsAndOversizeIsRejected() {
        for (channel in Channel.entries) {
            val frame = Frame(channel, ByteArray(channel.maxPayload) { 'x'.code.toByte() })
            assertEquals(listOf(frame), FrameDecoder().feed(Framing.encode(frame)))
            val e = assertThrows(ProtocolException::class.java) {
                Framing.encode(Frame(channel, ByteArray(channel.maxPayload + 1)))
            }
            assertEquals("frame_too_large", e.code)
        }
    }

    @Test
    fun audioChannelRoundTrips() {
        val frame = Frame(Channel.AUDIO, ByteArray(4096) { it.toByte() })
        assertEquals(listOf(frame), FrameDecoder().feed(Framing.encode(frame)))
    }

    @Test
    fun flagsOnJsonChannelsAreRejected() {
        assertThrows(IllegalArgumentException::class.java) {
            Framing.encode(Frame(Channel.CONTROL, "{}".toByteArray(), flags = 1))
        }
    }
}
