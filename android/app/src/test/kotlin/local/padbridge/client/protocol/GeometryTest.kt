package local.padbridge.client.protocol

import org.junit.Assert.assertEquals
import org.junit.Test

class GeometryTest {
    @Test
    fun padGoLandscapeLetterboxes16by9() {
        // Pad Go landscape window 2408x1720, 1280x720 stream -> 2408x1354 centred vertically.
        assertEquals(Box(0, 183, 2408, 1354), Geometry.fit(2408, 1720, 1280, 720))
    }

    @Test
    fun tallVideoPillarboxes() {
        assertEquals(Box(560, 0, 800, 1000), Geometry.fit(1920, 1000, 800, 1000))
    }

    @Test
    fun degenerateInputsNeverDivideByZero() {
        assertEquals(Box(0, 0, 1, 1), Geometry.fit(0, 100, 1280, 720))
        assertEquals(Box(0, 0, 1, 1), Geometry.fit(100, 100, 0, 720))
    }

    @Test
    fun messageHasEverySchemaField() {
        val m = Geometry(2408, 1720, Box(0, 183, 2408, 1354), 90, 360).toMessage(3)
        assertEquals("geometry", m.getString("type"))
        assertEquals(3, m.getLong("epoch"))
        assertEquals(1354, m.getJSONObject("content_rect").getInt("h"))
        assertEquals(90, m.getInt("device_rotation"))
        assertEquals(0, m.getInt("video_rotation"))
        for (k in listOf("left", "top", "right", "bottom")) assertEquals(0, m.getJSONObject("insets").getInt(k))
        assertEquals(360, m.getInt("density_dpi"))
    }
}
