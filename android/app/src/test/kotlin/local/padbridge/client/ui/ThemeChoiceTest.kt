package local.padbridge.client.ui

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ThemeChoiceTest {
    @Test
    fun onlySystemFollowsTheDevice() {
        for (system in listOf(false, true)) {
            assertEquals(system, ThemeChoice.SYSTEM.isDark(system))
            assertFalse(ThemeChoice.LIGHT.isDark(system))
            assertTrue(ThemeChoice.DARK.isDark(system))
        }
    }

    @Test
    fun aStoredChoiceComesBackAndSystemIsTheDefault() {
        for (choice in ThemeChoice.entries) assertEquals(choice, ThemeChoice.from(choice.name))
        assertEquals(ThemeChoice.SYSTEM, ThemeChoice.from(null))
        assertEquals(ThemeChoice.SYSTEM, ThemeChoice.from("SEPIA"))
    }
}
