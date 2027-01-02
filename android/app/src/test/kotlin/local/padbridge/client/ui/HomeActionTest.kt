package local.padbridge.client.ui

import local.padbridge.client.protocol.ConnectionState
import local.padbridge.client.protocol.HostAddress
import local.padbridge.client.protocol.Session
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class HomeActionTest {
    private val connected = ConnectionState.Connected(Session("s", 8, setOf("video.mirror"), "k", hostName = "desk"))

    @Test
    fun withoutAPcItLeadsToDevicesInEveryMode() {
        for (state in listOf(ConnectionState.Idle, ConnectionState.NotPaired, ConnectionState.Connecting)) {
            for (mode in Mode.entries) {
                val action = homeAction(AppUi(state = state, mode = mode))
                assertTrue(action.leadsTo == LeadsTo.DEVICES && action.enabled)
                assertEquals("Choose a PC", action.label)
            }
        }
    }

    @Test
    fun whileTheChosenPcIsAwayItIsNamedAndAnotherCanBeChosen() {
        val action = homeAction(AppUi(state = ConnectionState.Disconnected("host not running"), waitingFor = "desk"))
        assertEquals("Choose another PC", action.label)
        assertTrue(action.hint.startsWith("Waiting for desk.") && action.leadsTo == LeadsTo.DEVICES)
        val refused = homeAction(AppUi(state = ConnectionState.AuthFailed("no", "k"), waitingFor = "desk"))
        assertTrue("Pair again" in refused.hint)
        assertEquals("Use tv instead of desk?", useQuestion("tv", "desk"))
        assertEquals("Use tv?", useQuestion("tv", null))
    }

    @Test
    fun withAPcItStartsTheModeOnceThereIsADisplayForIt() {
        val extend = homeAction(AppUi(state = connected, mode = Mode.EXTEND))
        assertTrue(extend.enabled && extend.leadsTo == LeadsTo.MODE)
        val mirror = homeAction(AppUi(state = connected, mode = Mode.MIRROR))
        assertFalse(mirror.enabled || mirror.leadsTo != LeadsTo.MODE)
    }

    @Test
    fun onWifiTheSecondScreenLeadsToWirelessDebuggingWhileItIsOff() {
        val wifi = connected.copy(address = HostAddress("192.168.1.10", 27201))
        fun leadsTo(state: ConnectionState, mode: Mode, off: Boolean) =
            homeAction(AppUi(state = state, mode = mode, wirelessDebuggingOff = off)).leadsTo
        assertEquals(LeadsTo.WIRELESS_DEBUGGING, leadsTo(wifi, Mode.SECOND_SCREEN, off = true))
        assertEquals(LeadsTo.MODE, leadsTo(wifi, Mode.SECOND_SCREEN, off = false))
        assertEquals(LeadsTo.MODE, leadsTo(wifi, Mode.MIRROR, off = true))
        assertEquals(LeadsTo.MODE, leadsTo(connected, Mode.SECOND_SCREEN, off = true)) // the cable
    }
}
