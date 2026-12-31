package local.padbridge.client.ui

/**
 * When the stats line over the PC picture is visible: for [HOLD_MS] after the first picture
 * of each connection, or always if the user asked for it. A restarted stream within the same
 * connection does not bring it back.
 */
class StatsLine {
    private var session: String? = null
    private var since = 0L

    /** Call when a picture is on screen; returns how much longer to show the line (0: hide it). */
    fun remainingMs(sessionId: String, nowMs: Long): Long {
        if (sessionId != session) {
            session = sessionId
            since = nowMs
        }
        return (since + HOLD_MS - nowMs).coerceIn(0, HOLD_MS)
    }

    companion object {
        const val HOLD_MS = 4_000L
    }
}
