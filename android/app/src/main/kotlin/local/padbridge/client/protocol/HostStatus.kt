package local.padbridge.client.protocol

import org.json.JSONObject

/** Host component health from a `status` message (PROTOCOL.md §9). */
data class ComponentStatus(val state: String, val detail: String = "", val name: String = "")

data class HostStatus(val components: Map<String, ComponentStatus>) {
    companion object {
        val COMPONENTS = listOf("display", "capture", "encoder", "input")

        fun fromMessage(message: JSONObject): HostStatus {
            val comps = message.optJSONObject("components")
                ?: throw ProtocolException("invalid_message", "status without components")
            return HostStatus(
                COMPONENTS.associateWith { key ->
                    val c = comps.optJSONObject(key)
                    ComponentStatus(
                        state = c?.optString("state", "unknown") ?: "missing",
                        detail = c?.optString("detail", "").orEmpty(),
                        name = c?.optString("name", "").orEmpty(),
                    )
                },
            )
        }
    }
}
