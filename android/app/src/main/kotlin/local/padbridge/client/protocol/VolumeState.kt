package local.padbridge.client.protocol

import org.json.JSONObject

/** The PC's output volume from a `volume_state` message (PROTOCOL.md §7.4). */
data class VolumeState(val level: Double, val muted: Boolean, val device: String = "") {
    /** Whole percent, as the PC's sound settings show it. */
    val percent: Int get() = Math.round(level * 100).toInt()

    companion object {
        /** Volume key step, as a fraction of full volume. */
        const val STEP = 0.05

        fun fromMessage(message: JSONObject) = VolumeState(
            level = message.optDouble("level", 0.0).let { if (it.isNaN()) 0.0 else it.coerceIn(0.0, 1.0) },
            muted = message.optBoolean("muted"),
            device = message.optString("device", "").take(64),
        )

        /** The level one volume-key press away, snapped to the STEP grid like GNOME does. */
        fun stepped(level: Double, up: Boolean): Double {
            val steps = level / STEP
            val next = if (up) Math.floor(steps + 1e-6) + 1 else Math.ceil(steps - 1e-6) - 1
            return (next * STEP).coerceIn(0.0, 1.0)
        }
    }
}
