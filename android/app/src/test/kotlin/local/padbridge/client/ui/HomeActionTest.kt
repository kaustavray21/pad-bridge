package local.padbridge.client.ui

import local.padbridge.client.protocol.ConnectionState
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
                assertTrue(action.choosePc && action.enabled)
                assertEquals("Choose a PC", action.label)
            }
        }
    }

    @Test
    fun withAPcItStartsTheModeOnceThereIsADisplayForIt() {
        val extend = homeAction(AppUi(state = connected, mode = Mode.EXTEND))
        assertTrue(extend.enabled && !extend.choosePc)
        val mirror = homeAction(AppUi(state = connected, mode = Mode.MIRROR))
        assertFalse(mirror.enabled || mirror.choosePc)
    }
}
