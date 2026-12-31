package local.padbridge.client.ui

import org.junit.Assert.assertEquals
import org.junit.Test

class PageForTest {
    @Test
    fun aRunningModeHasItsOwnPage() {
        for (from in listOf(Screen.HOME, Screen.EXTEND, Screen.MIRRORING, Screen.SECOND_SCREEN)) {
            assertEquals(Screen.MIRRORING, pageFor(from, mirroring = true, secondScreen = false))
            assertEquals(Screen.SECOND_SCREEN, pageFor(from, mirroring = false, secondScreen = true))
        }
    }

    @Test
    fun itNeverPullsTheUserAwayFromDevicesOrSettings() {
        for (page in listOf(Screen.DEVICES, Screen.SETTINGS)) {
            for (on in listOf(true, false)) assertEquals(page, pageFor(page, mirroring = on, secondScreen = !on))
        }
    }

    @Test
    fun whenItEndsItsPageGivesWayToHome() {
        assertEquals(Screen.HOME, pageFor(Screen.MIRRORING, mirroring = false, secondScreen = false))
        assertEquals(Screen.HOME, pageFor(Screen.SECOND_SCREEN, mirroring = false, secondScreen = false))
        assertEquals(Screen.EXTEND, pageFor(Screen.EXTEND, mirroring = false, secondScreen = false))
    }
}
