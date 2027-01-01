package local.padbridge.client.protocol

import org.json.JSONObject

/**
 * The text box on the client's monitor that has the cursor (PROTOCOL.md §8.1), in normalized
 * video space. [tap] counts the taps that led to one, so that a keyboard the user has closed
 * comes back with the next tap and not by itself.
 */
data class TextFocus(val x: Double, val y: Double, val w: Double, val h: Double, val tap: Int) {
    /** In window pixels, for a picture shown in [content]. */
    fun inWindow(content: Box) = Box(
        content.x + (x * content.w).toInt(), content.y + (y * content.h).toInt(), (w * content.w).toInt(), (h * content.h).toInt(),
    )

    companion object {
        /** Null when no text box has the cursor any more. [taps] is the count before this message. */
        fun fromMessage(message: JSONObject, taps: Int): TextFocus? {
            if (!message.optBoolean("active")) return null
            val rect = message.optJSONObject("rect") ?: throw ProtocolException("invalid_message", "text_focus without rect")
            fun side(name: String) = rect.optDouble(name, 0.0).coerceIn(0.0, 1.0)
            return TextFocus(side("x"), side("y"), side("w"), side("h"), if (message.optBoolean("tapped")) taps + 1 else taps)
        }
    }
}
