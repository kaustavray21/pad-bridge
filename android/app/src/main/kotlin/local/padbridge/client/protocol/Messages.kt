package local.padbridge.client.protocol

import java.nio.ByteBuffer
import java.nio.charset.CharacterCodingException
import java.nio.charset.CodingErrorAction
import org.json.JSONException
import org.json.JSONObject

/** JSON control/input message (de)serialisation (PROTOCOL.md §3). */
object Messages {
    val CONTROL_TYPES = setOf(
        "challenge", "hello", "welcome", "geometry", "geometry_ack", "stream_config",
        "keyframe_request", "mode", "status", "ping", "pong", "error", "bye",
        "volume", "volume_state",
        "camera_start", "camera_stop", "camera_state", "camera_wanted", "camera_keyframe_request",
        "displays", "mirror_start", "mirror_stop", "mirror_state", "mirror_keyframe_request",
        "audio_outputs", "audio_output", "open_url",
        "second_screen_start", "second_screen_state", "second_screen_stop", "second_screen_app",
        "second_screen_key",
        "tablet_audio", "tablet_audio_state", "text_focus",
        "pair_request", "pair_nonce", "pair_reveal", "pair_confirm", "pair_result",
    )
    val INPUT_TYPES = setOf("touch", "pointer", "key", "text", "input_ack")

    fun channelOf(type: String): Channel? = when (type) {
        in CONTROL_TYPES -> Channel.CONTROL
        in INPUT_TYPES -> Channel.INPUT
        else -> null
    }

    fun encode(message: JSONObject): Frame {
        val type = message.optString("type")
        val channel = requireNotNull(channelOf(type)) { "unknown message type '$type'" }
        return Frame(channel, message.toString().toByteArray(Charsets.UTF_8))
    }

    fun decode(frame: Frame): JSONObject {
        require(frame.channel == Channel.CONTROL || frame.channel == Channel.INPUT) { "${frame.channel} frames are binary, not JSON" }
        val text = try {
            Charsets.UTF_8.newDecoder()
                .onMalformedInput(CodingErrorAction.REPORT)
                .onUnmappableCharacter(CodingErrorAction.REPORT)
                .decode(ByteBuffer.wrap(frame.payload)).toString()
        } catch (e: CharacterCodingException) {
            throw ProtocolException("invalid_message", "payload is not UTF-8")
        }
        val message = try {
            JSONObject(text)
        } catch (e: JSONException) {
            throw ProtocolException("invalid_message", "payload must be a JSON object")
        }
        val type = message.opt("type") as? String
            ?: throw ProtocolException("invalid_message", "missing string 'type'")
        val expected = channelOf(type) ?: throw ProtocolException("unknown_type", "unknown type '$type'")
        if (expected != frame.channel) {
            throw ProtocolException("invalid_message", "'$type' is not allowed on ${frame.channel}")
        }
        return message
    }
}
