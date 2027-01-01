package local.padbridge.client.ui

import local.padbridge.client.protocol.Box
import local.padbridge.client.protocol.TextFocus
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class KeyboardLayoutTest {
    @Test
    fun everyCharacterOfAPlainKeyboardCanBeTyped() {
        val keys = KeyPage.entries.flatMap { keyRows(it).flatten() }.filterIsInstance<Key.Char>().map { it.text }
        val typed = (keys + keys.map { it.uppercase() }).toSet()
        assertEquals(emptyList<String>(), (' '..'~').map { it.toString() } - typed)
    }

    @Test
    fun noRowIsWiderThanTenKeysAndEveryPageHasBackspaceAndEnter() {
        for (page in KeyPage.entries) {
            val rows = keyRows(page)
            assertEquals(4, rows.size)
            for (row in rows) assertTrue("$page $row", row.sumOf { it.weight.toDouble() } <= 10.0)
            val named = rows.flatten().filterIsInstance<Key.Named>().map { it.keysym }
            assertTrue(named.containsAll(listOf(Keysym.BACKSPACE, Keysym.ENTER)))
        }
    }

    @Test
    fun shiftIsForOneLetterUnlessTappedTwiceQuickly() {
        assertEquals(ShiftState.OFF, ShiftState.OFF.tapped(false).afterLetter())
        assertEquals(ShiftState.LOCKED, ShiftState.OFF.tapped(false).tapped(quickly = true).afterLetter())
        assertEquals(ShiftState.OFF, ShiftState.ONCE.tapped(quickly = false))
        assertEquals(ShiftState.OFF, ShiftState.LOCKED.tapped(quickly = true))
    }

    private fun spot(field: Box, tapX: Int = 500, now: Spot? = null) = keyboardSpot(field, 300, 200, 1000, 700, tapX, 16, now)

    @Test
    fun theKeyboardIsBelowTheTextBoxUnderTheFinger() {
        assertEquals(Spot(350, 156), spot(Box(100, 100, 800, 40)))
    }

    @Test
    fun itStaysInTheWindow() {
        assertEquals(Spot(16, 156), spot(Box(0, 100, 50, 40), tapX = 5))
        assertEquals(Spot(684, 156), spot(Box(900, 100, 90, 40), tapX = 990))
        assertEquals(Spot(350, 384), spot(Box(100, 600, 800, 40))) // no room below
        assertEquals(Spot(350, 484), spot(Box(0, 10, 1000, 680))) // nor above
    }

    @Test
    fun itOnlyMovesWhenTheCursorComesUnderIt() {
        val now = Spot(350, 156)
        assertEquals(now, spot(Box(100, 110, 0, 20), now = now))
        assertEquals(Spot(350, 196), spot(Box(100, 160, 0, 20), now = now))
    }

    @Test
    fun aDragKeepsItInTheWindow() {
        assertEquals(Spot(700, 0), Spot(650, 20).movedBy(200f, -90f, 300, 200, 1000, 700))
    }

    @Test
    fun draggingItsCornerOutwardsMakesItLargerWithinTheWindow() {
        fun size(dx: Float, dy: Float, scale: Float = 1f) = resized(scale, dx, dy, 300, 200, 1000, 300)
        assertEquals(1.2f, size(-60f, -40f), 0.001f)
        assertEquals(0.9f, size(30f, 20f), 0.001f)
        assertEquals(MIN_KEYBOARD, size(900f, 900f), 0.001f)
        assertEquals(1.5f, size(-900f, -900f), 0.001f) // as high as the window
        assertEquals(1.5f, size(0f, 0f, scale = 1.8f), 0.001f) // remembered from a larger one
    }

    @Test
    fun theTextBoxIsPlacedInsideTheLetterboxedPicture() {
        assertEquals(Box(600, 120, 100, 50), TextFocus(0.5, 0.02, 0.1, 0.05, 1).inWindow(Box(100, 100, 1000, 1000)))
    }
}
