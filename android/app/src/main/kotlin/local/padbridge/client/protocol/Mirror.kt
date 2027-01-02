package local.padbridge.client.protocol

import org.json.JSONObject

/** A PC display that can show the mirror, from a `displays` message (PROTOCOL.md §7.5). */
data class DisplayInfo(
    val id: String,
    val name: String,
    val width: Int,
    val height: Int,
    val refresh: Double,
    val isDefault: Boolean,
) {
    val label: String get() = "$name · ${width}×$height"

    companion object {
        fun listFrom(message: JSONObject): List<DisplayInfo> {
            val array = message.optJSONArray("displays") ?: return emptyList()
            return (0 until minOf(array.length(), 16)).mapNotNull { i ->
                val d = array.optJSONObject(i) ?: return@mapNotNull null
                val id = d.optString("id").take(64)
                if (id.isEmpty()) return@mapNotNull null
                DisplayInfo(
                    id, d.optString("name", id).take(64), d.optInt("width"), d.optInt("height"),
                    d.optDouble("refresh", 0.0).let { if (it.isNaN()) 0.0 else it }, d.optBoolean("default"),
                )
            }
        }
    }
}

/** A PC sound output from `audio_outputs` (PROTOCOL.md §7.6). */
data class SoundOutput(val id: String, val name: String, val kind: String, val isDefault: Boolean) {
    companion object {
        fun listFrom(message: JSONObject): List<SoundOutput> {
            val array = message.optJSONArray("outputs") ?: return emptyList()
            return (0 until minOf(array.length(), 16)).mapNotNull { i ->
                val o = array.optJSONObject(i) ?: return@mapNotNull null
                val id = o.optString("id").take(128)
                if (id.isEmpty()) null else SoundOutput(id, o.optString("name", id).take(64), o.optString("kind", "other"), o.optBoolean("default"))
            }
        }
    }
}

/** The second screen's state from `second_screen_state` (PROTOCOL.md §7.8). */
data class SecondScreenStatus(
    val state: String,
    val display: String = "",
    val detail: String = "",
    /** The second display's Android id (1.6), so apps can be opened there directly. */
    val androidDisplay: Int? = null,
) {
    val running: Boolean get() = state == "starting" || state == "showing"

    companion object {
        fun fromMessage(m: JSONObject) = SecondScreenStatus(
            m.optString("state", "failed"), m.optString("display", "").take(64), m.optString("detail", "").take(256),
            if (m.has("android_display")) m.optInt("android_display") else null,
        )
    }
}

/** Where the tablet's sound plays, from `tablet_audio_state` (PROTOCOL.md §7.9). */
data class TabletAudioStatus(val output: String = "tablet", val state: String = "tablet", val detail: String = "") {
    companion object {
        fun fromMessage(m: JSONObject) = TabletAudioStatus(
            m.optString("output", "tablet").take(128), m.optString("state", "tablet"), m.optString("detail", "").take(256),
        )
    }
}

/** The host viewer's state from `mirror_state` (PROTOCOL.md §7.5). */
data class MirrorStatus(val state: String, val display: String = "", val detail: String = "", val epoch: Long = 0) {
    /** The host is no longer showing the mirror: stop capturing. */
    val ended: Boolean get() = state == "failed" || state == "stopped"

    companion object {
        fun fromMessage(m: JSONObject) = MirrorStatus(
            m.optString("state", "failed"), m.optString("display", "").take(64), m.optString("detail", "").take(256),
            m.optLong("stream_epoch"), // only for the camera (§7.10)
        )
    }
}

/**
 * What the mirror sends, in order: control messages (mirror_start/stop) and access units, so
 * a mirror_start always reaches the host before the frames of its epoch. At most
 * [MAX_UNITS] units wait; beyond that the backlog is dropped and sending resumes at the next
 * keyframe (§7.5). Thread-safe.
 */
class MirrorQueue {
    sealed interface Item {
        data class Control(val message: JSONObject) : Item
        class Unit(val unit: AccessUnit) : Item
    }

    private val items = ArrayDeque<Item>()
    private var units = 0
    private var needKey = false
    var dropped = 0L
        private set

    /** Queues a unit; false when it was dropped (the encoder should make a keyframe). */
    @Synchronized
    fun offer(unit: AccessUnit): Boolean {
        val key = unit.keyframe || unit.configOnly
        if (needKey && !key) {
            dropped++
            return false
        }
        if (units >= MAX_UNITS) {
            dropped += units
            items.removeAll { it is Item.Unit }
            units = 0
            if (!key) {
                needKey = true
                dropped++
                return false
            }
        }
        if (unit.keyframe) needKey = false
        items.addLast(Item.Unit(unit))
        units++
        (this as Object).notifyAll()
        return true
    }

    @Synchronized
    fun control(message: JSONObject) {
        items.addLast(Item.Control(message))
        (this as Object).notifyAll()
    }

    /** Blocks until something is queued; throws InterruptedException when interrupted. */
    @Synchronized
    fun take(): Item {
        while (items.isEmpty()) (this as Object).wait()
        val item = items.removeFirst()
        if (item is Item.Unit) units--
        return item
    }

    @Synchronized
    fun clear() {
        items.clear()
        units = 0
        needKey = false
    }

    @Synchronized
    fun size(): Int = items.size

    companion object {
        const val MAX_UNITS = 15
    }
}
