package local.padbridge.client.camera

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class CameraSessionTest {
    @Test
    fun thePictureIsTurnedUpright() {
        assertEquals(90, uprightRotation(90, 0, front = false)) // a phone held upright
        assertEquals(0, uprightRotation(90, 90, front = false)) // and on its side
        assertEquals(180, uprightRotation(90, 270, front = false))
        assertEquals(270, uprightRotation(270, 0, front = true))
        assertEquals(0, uprightRotation(270, 90, front = true))
    }

    @Test
    fun theSizeIsWideAndNotLarge() {
        assertEquals(1280 to 720, cameraSize(listOf(4000 to 3000, 1920 to 1080, 1280 to 720, 1280 to 960)))
        assertEquals(1920 to 1080, cameraSize(listOf(4000 to 3000, 1920 to 1080, 640 to 480)))
        assertNull(cameraSize(listOf(4000 to 3000)))
    }
}
