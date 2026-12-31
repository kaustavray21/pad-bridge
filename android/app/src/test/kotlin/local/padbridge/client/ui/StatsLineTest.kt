package local.padbridge.client.ui

import org.junit.Assert.assertEquals
import org.junit.Test

class StatsLineTest {
    private val line = StatsLine()

    @Test
    fun hidesAfterTheHoldTime() {
        assertEquals(StatsLine.HOLD_MS, line.remainingMs("a", 10_000))
        assertEquals(1, line.remainingMs("a", 10_000 + StatsLine.HOLD_MS - 1))
        assertEquals(0, line.remainingMs("a", 10_000 + StatsLine.HOLD_MS))
    }

    @Test
    fun staysHiddenForTheRestOfTheConnection() {
        line.remainingMs("a", 0)
        assertEquals(0, line.remainingMs("a", 60_000))
        assertEquals(0, line.remainingMs("a", 600_000))
    }

    @Test
    fun showsAgainOnTheNextConnection() {
        line.remainingMs("a", 0)
        assertEquals(0, line.remainingMs("a", 60_000))
        assertEquals(StatsLine.HOLD_MS, line.remainingMs("b", 61_000))
    }
}
