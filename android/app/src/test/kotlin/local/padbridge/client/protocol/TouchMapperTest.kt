package local.padbridge.client.protocol

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class TouchMapperTest {
    // Pad Go landscape: 2408x1720 window, 16:9 video letterboxed to y 183..1537.
    private val box = Box(0, 183, 2408, 1354)

    private fun JSONObject.triple() = Triple(getString("action"), getDouble("x"), getDouble("y"))

    @Test
    fun tapMapsToNormalizedVideoCoordinates() {
        val m = TouchMapper()
        val centre = Pointer(0, 1204f, 860f)
        val down = m.contacts(TouchAction.DOWN, centre, listOf(centre), box).single().triple()
        assertEquals("down", down.first)
        assertEquals(0.5, down.second, 1e-6)
        assertEquals(0.5, down.third, 1e-3)
        assertEquals("up", m.contacts(TouchAction.UP, centre, listOf(centre), box).single().getString("action"))
    }

    @Test
    fun cornersOfTheVideoMapToZeroAndOne() {
        val m = TouchMapper()
        val tl = Pointer(0, 0f, 183f)
        assertEquals(Triple("down", 0.0, 0.0), m.contacts(TouchAction.DOWN, tl, listOf(tl), box).single().triple())
        val br = Pointer(0, 2407.9f, 1536.9f)
        val move = m.contacts(TouchAction.MOVE, null, listOf(br), box).single().triple()
        assertEquals(1.0, move.second, 1e-4)
        assertEquals(1.0, move.third, 1e-4)
    }

    @Test
    fun touchStartingInLetterboxIsIgnoredForItsLifetime() {
        val m = TouchMapper()
        val bar = Pointer(0, 1200f, 50f)
        assertTrue(m.contacts(TouchAction.DOWN, bar, listOf(bar), box).isEmpty())
        val inVideo = Pointer(0, 1200f, 900f)
        assertTrue(m.contacts(TouchAction.MOVE, null, listOf(inVideo), box).isEmpty())
        assertTrue(m.contacts(TouchAction.UP, inVideo, listOf(inVideo), box).isEmpty())
    }

    @Test
    fun dragLeavingTheVideoIsClampedNotDropped() {
        val m = TouchMapper()
        val start = Pointer(0, 100f, 300f)
        m.contacts(TouchAction.DOWN, start, listOf(start), box)
        val out = Pointer(0, -50f, 1700f)
        assertEquals(Triple("move", 0.0, 1.0), m.contacts(TouchAction.MOVE, null, listOf(out), box).single().triple())
    }

    @Test
    fun multiTouchAndCancel() {
        val m = TouchMapper()
        val a = Pointer(0, 500f, 500f)
        val b = Pointer(1, 1500f, 800f)
        m.contacts(TouchAction.DOWN, a, listOf(a), box)
        assertEquals(1, m.contacts(TouchAction.POINTER_DOWN, b, listOf(a, b), box).single().getInt("id"))
        assertEquals(listOf(0, 1), m.contacts(TouchAction.MOVE, null, listOf(a, b), box).map { it.getInt("id") })
        val cancel = m.contacts(TouchAction.CANCEL, null, listOf(a, b), box)
        assertEquals(listOf("cancel", "cancel"), cancel.map { it.getString("action") })
        assertTrue(m.contacts(TouchAction.MOVE, null, listOf(a, b), box).isEmpty())
    }
}
