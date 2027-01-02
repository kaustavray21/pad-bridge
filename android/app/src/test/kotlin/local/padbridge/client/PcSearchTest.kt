package local.padbridge.client

import local.padbridge.client.protocol.HostAddress
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** Time passes only in [pass], so nothing here waits. */
class PcSearchTest {
    private var time = 0L
    private val timers = mutableListOf<Pair<Long, () -> Unit>>()
    private var running = false
    private var starts = 0
    private var changes = 0
    private val search = PcSearch(
        start = { running = true; starts++ },
        stop = { running = false },
        later = { ms, call -> (time + ms to call).let { timers += it; { timers.remove(it) } } },
        now = { time },
        onChange = { changes++ },
    )
    private val desk = FoundPc("desk", "d".repeat(16), HostAddress("10.0.0.2"))

    private fun pass(ms: Long) {
        time += ms
        timers.filter { it.first <= time }.forEach { timers.remove(it); it.second() }
    }

    @Test
    fun aSearchStartsOnlyWhenAskedAndEndsAfter30Seconds() {
        assertFalse(running)
        search.search()
        assertTrue(running && search.state == SearchState.SEARCHING)
        search.found(listOf(desk), wanted = false)
        pass(20_000)
        search.search() // impatient: neither longer nor anew
        pass(9_999)
        assertTrue(running && starts == 1)
        pass(1)
        assertFalse(running)
        assertEquals(SearchState.FINISHED to listOf(desk), search.state to search.results)
        assertTrue(timers.isEmpty())
        search.search()
        assertTrue(running && search.results.isEmpty())
    }

    @Test
    fun leavingThePageForgetsTheResultsAndHidingTheAppKeepsThem() {
        search.search()
        search.found(listOf(desk), wanted = false)
        search.hide()
        assertEquals(listOf(desk), search.results)
        assertFalse(running)
        search.search()
        search.leave()
        assertTrue(!running && timers.isEmpty() && search.results.isEmpty() && search.state == SearchState.IDLE)
    }

    @Test
    fun aLostPcIsLookedForShortlyAndAtMostOnceAMinute() {
        search.failed(allowed = true)
        assertFalse("one failure may be a restart", running)
        search.failed(allowed = true)
        assertTrue(running)
        assertEquals("it is not shown as a search", SearchState.IDLE, search.state)
        search.found(listOf(desk), wanted = false)
        assertTrue(search.results.isEmpty() && changes == 0)
        pass(10_000)
        assertFalse(running)
        repeat(49) { pass(1_000); search.failed(allowed = true) }
        assertEquals(1, starts)
        pass(1_000)
        search.failed(allowed = true)
        assertTrue(running && starts == 2)
    }

    @Test
    fun theLookupEndsWhenThePcIsSeenOrAnswersOrTheAppIsHidden() {
        val ends = listOf<() -> Unit>({ search.found(listOf(desk), wanted = true) }, search::settled, search::hide)
        for (end in ends) {
            search.networkChanged(allowed = true)
            assertTrue(running)
            end()
            assertTrue(!running && timers.isEmpty())
        }
    }

    @Test
    fun nothingIsLookedForInTheBackground() {
        repeat(10) { pass(60_000); search.failed(allowed = false) }
        search.networkChanged(allowed = false)
        assertEquals(0, starts)
        search.failed(allowed = true) // back on screen
        assertTrue(running)
    }

    @Test
    fun aNewNetworkIsSearchedAtOnceAndTheUsersSearchGoesOnThere() {
        repeat(2) { search.failed(allowed = true) }
        pass(10_000)
        search.networkChanged(allowed = true)
        assertTrue(running && starts == 2)
        search.search()
        pass(20_000)
        search.networkChanged(allowed = true)
        assertTrue(running && search.state == SearchState.SEARCHING)
        pass(10_000)
        assertFalse(running)
    }
}
