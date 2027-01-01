package local.padbridge.client.ui

import java.time.LocalDateTime
import java.time.ZoneOffset
import local.padbridge.client.FoundPc
import local.padbridge.client.Pc
import local.padbridge.client.SearchState
import local.padbridge.client.protocol.ConnectionState
import local.padbridge.client.protocol.Credentials
import local.padbridge.client.protocol.HostAddress
import local.padbridge.client.protocol.Session
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class PcListTest {
    private val zone = ZoneOffset.ofHoursMinutes(5, 30)
    private val now = at(2026, 12, 31, 1, 0)
    private fun at(y: Int, mo: Int, d: Int, h: Int, mi: Int) = LocalDateTime.of(y, mo, d, h, mi).toInstant(zone).toEpochMilli()
    private fun pc(id: String, used: Long = 0) = Pc(Credentials("key-$id", ByteArray(32), hostId = id), id, lastUsed = used)
    private fun found(id: String) = FoundPc(id, id, HostAddress("192.168.1.4"))
    private fun list(state: ConnectionState, wanted: String? = null, vararg found: FoundPc) =
        pcList(listOf(pc("desk", now), pc("laptop"), pc("old", now - 1)), found.toList(), state, wanted, now, zone)

    @Test
    fun everyPcHasOneStateAndTheMostUsefulComesFirst() {
        val connected = ConnectionState.Connected(Session("s", 8, emptySet(), "key-old"), rttMs = 8.6, address = HostAddress("192.168.1.9"))
        val shown = list(connected, null, found("zeta"), found("laptop"), found("alpha"))
        assertEquals(
            listOf("old" to PcState.CONNECTED, "laptop" to PcState.AVAILABLE, "desk" to PcState.OFFLINE, "alpha" to PcState.NEW, "zeta" to PcState.NEW),
            shown.map { it.name to it.state },
        )
        assertEquals("Connected · Wi-Fi · 9 ms", shown[0].detail)
        assertEquals(HostAddress("192.168.1.4"), shown[1].address)
        assertTrue(shown.takeLast(2).all { it.keyId == null })
    }

    @Test
    fun theChosenPcIsConnectingUntilItAnswersOrRefuses() {
        assertEquals("laptop" to PcState.CONNECTING, list(ConnectionState.Connecting, "key-laptop").first().let { it.name to it.state })
        val refused = list(ConnectionState.AuthFailed("no", "key-laptop"), "key-laptop").first()
        assertEquals("laptop" to PcState.REJECTED, refused.name to refused.state)
    }

    @Test
    fun theHintFollowsTheSearch() {
        val hints = SearchState.entries.map { searchHint(wifi = true, it) }
        assertTrue("tap Search" in hints[0].second && hints[1].first == "Searching…" && "same network" in hints[2].second)
        assertTrue(SearchState.entries.all { searchHint(wifi = false, it).first == "No Wi-Fi" })
    }

    @Test
    fun lastSeenFollowsTheCalendar() {
        assertEquals("Not connected yet", lastSeen(0, now, zone))
        assertEquals("Last connected today at 00:55", lastSeen(at(2026, 12, 31, 0, 55), now, zone))
        assertEquals("Last connected yesterday", lastSeen(at(2026, 12, 30, 23, 0), now, zone))
        assertEquals("Last connected 3 days ago", lastSeen(at(2026, 12, 28, 9, 0), now, zone))
        assertEquals("Last connected on 1 November 2026", lastSeen(at(2026, 11, 1, 9, 0), now, zone))
        assertEquals("Last connected today at 09:00", lastSeen(at(2027, 1, 1, 9, 0), now, zone)) // the clock was changed
    }

    @Test
    fun theConnectionButtonNamesThePc() {
        val session = Session("s", 8, emptySet(), "k", hostName = "desk")
        assertEquals("desk", connectionLabel(ConnectionState.Connected(session)))
        assertEquals("Connected", connectionLabel(ConnectionState.Connected(session.copy(hostName = null)))) // an older PC
        assertEquals("Pair a PC", connectionLabel(ConnectionState.NotPaired))
        assertEquals("Waiting for desk", connectionLabel(ConnectionState.Connecting, "desk"))
        assertEquals("Not connected", connectionLabel(ConnectionState.Idle))
    }
}
