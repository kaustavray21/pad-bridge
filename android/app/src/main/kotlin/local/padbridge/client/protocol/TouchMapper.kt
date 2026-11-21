package local.padbridge.client.protocol

import org.json.JSONObject

/** One pointer of a MotionEvent, in window pixels. */
data class Pointer(val id: Int, val x: Float, val y: Float)

/** Touch actions, mirroring MotionEvent's masked actions without depending on android.view. */
enum class TouchAction { DOWN, POINTER_DOWN, MOVE, POINTER_UP, UP, CANCEL }

/**
 * Converts pointer events into PROTOCOL.md §8 `touch` contacts in normalized video space.
 * A contact that starts outside the video (letterbox) is ignored for its whole lifetime.
 * Not thread-safe; use from the UI thread.
 */
class TouchMapper {
    private val active = mutableSetOf<Int>()

    fun contacts(action: TouchAction, actionPointer: Pointer?, pointers: List<Pointer>, box: Box): List<JSONObject> {
        fun contact(p: Pointer, kind: String) = JSONObject()
            .put("id", p.id)
            .put("action", kind)
            .put("x", clamp((p.x - box.x) / box.w))
            .put("y", clamp((p.y - box.y) / box.h))

        return when (action) {
            TouchAction.DOWN, TouchAction.POINTER_DOWN -> {
                val p = actionPointer ?: return emptyList()
                if (action == TouchAction.DOWN) active.clear()
                if (!inside(p, box) || p.id !in 0..31) return emptyList()
                active += p.id
                listOf(contact(p, "down"))
            }
            TouchAction.MOVE -> pointers.filter { it.id in active }.map { contact(it, "move") }
            TouchAction.POINTER_UP, TouchAction.UP -> {
                val p = actionPointer ?: return emptyList()
                if (!active.remove(p.id)) return emptyList()
                listOf(contact(p, "up"))
            }
            TouchAction.CANCEL -> pointers.filter { it.id in active }.map { contact(it, "cancel") }
                .also { active.clear() }
        }
    }

    private fun inside(p: Pointer, b: Box) = p.x >= b.x && p.x < b.x + b.w && p.y >= b.y && p.y < b.y + b.h

    private fun clamp(v: Float): Double = v.toDouble().coerceIn(0.0, 1.0)
}
