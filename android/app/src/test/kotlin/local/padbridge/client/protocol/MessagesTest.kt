package local.padbridge.client.protocol

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Test

class MessagesTest {
    @Test
    fun roundTripPicksChannelFromType() {
        val msg = JSONObject().put("type", "text").put("seq", 1).put("t_us", 2).put("text", "héllo")
        val frame = Messages.encode(msg)
        assertEquals(Channel.INPUT, frame.channel)
        assertEquals(msg.toString(), Messages.decode(frame).toString())
    }

    @Test
    fun decodesHostStyleCompactJson() {
        val frame = Frame(Channel.CONTROL, """{"type":"ping","t_us":1}""".toByteArray())
        assertEquals(1, Messages.decode(frame).getInt("t_us"))
    }

    @Test
    fun decodeErrorsAreNonFatalWithSpecCodes() {
        val cases = listOf(
            Triple(Channel.CONTROL, "{not json".toByteArray(), "invalid_message"),
            Triple(Channel.CONTROL, byteArrayOf(0xff.toByte(), 0xfe.toByte()), "invalid_message"),
            Triple(Channel.CONTROL, "[1,2]".toByteArray(), "invalid_message"),
            Triple(Channel.CONTROL, """{"type":5}""".toByteArray(), "invalid_message"),
            Triple(Channel.CONTROL, """{"type":"clipboard"}""".toByteArray(), "unknown_type"),
            Triple(Channel.CONTROL, """{"type":"touch"}""".toByteArray(), "invalid_message"),
            Triple(Channel.INPUT, """{"type":"hello"}""".toByteArray(), "invalid_message"),
        )
        for ((channel, payload, code) in cases) {
            val e = assertThrows(ProtocolException::class.java) { Messages.decode(Frame(channel, payload)) }
            assertEquals(String(payload), code, e.code)
            assertFalse(e.fatal)
        }
    }

    @Test
    fun unknownTypeCannotBeEncoded() {
        assertThrows(IllegalArgumentException::class.java) { Messages.encode(JSONObject().put("type", "clipboard")) }
    }
}
