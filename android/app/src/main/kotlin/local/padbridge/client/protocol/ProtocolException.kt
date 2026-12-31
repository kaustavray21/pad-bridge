package local.padbridge.client.protocol

import org.json.JSONObject

/** A protocol violation carrying a PROTOCOL.md §10 error code. */
class ProtocolException(val code: String, val detail: String = "") :
    Exception(if (detail.isEmpty()) code else "$code: $detail") {

    init {
        require(code in FATAL_CODES || code in NON_FATAL_CODES) { "unknown error code $code" }
    }

    val fatal: Boolean get() = code in FATAL_CODES

    fun toMessage(): JSONObject = JSONObject()
        .put("type", "error")
        .put("code", code)
        .put("fatal", fatal)
        .apply { if (detail.isNotEmpty()) put("message", detail.take(1000)) }

    companion object {
        val FATAL_CODES = setOf(
            "version_unsupported", "auth_failed", "busy", "malformed_frame", "frame_too_large",
            "pairing_closed", "pairing_failed",
        )
        val NON_FATAL_CODES = setOf(
            "invalid_message", "unknown_type", "capability_missing", "not_ready", "internal",
        )
    }
}
