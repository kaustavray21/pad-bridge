package local.padbridge.client

import local.padbridge.client.protocol.Credentials
import local.padbridge.client.protocol.HostAddress
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class PcAskTest {
    private val me = "0b7d52e19c3fa684"
    private val address = HostAddress("192.168.1.4")
    private fun ask(vararg changes: Pair<String, String>): PcAsk? {
        val text = mapOf("do" to "pair", "for" to me, "id" to "d".repeat(16), "name" to "desk") + changes
        return PcAsk.from(me, address) { text[it].orEmpty() }
    }

    @Test
    fun onlyRequestsForThisDeviceCount() {
        assertEquals(PcAsk("pair", "desk", "d".repeat(16), address), ask())
        assertNull(ask("for" to "f".repeat(16)))
        assertNull(ask("for" to ""))
        assertNull(ask("do" to "erase"))
        assertEquals("192.168.1.4", ask("name" to "\n")!!.pcName)
    }

    @Test
    fun onlyTheSelectedPcMayCallTheDeviceOver() {
        val desk = Pc(Credentials("pad-1", ByteArray(32), hostId = "d".repeat(16)))
        val laptop = Pc(Credentials("pad-2", ByteArray(32), hostId = "a".repeat(16)))
        val connect = ask("do" to "connect")!!
        assertEquals(desk, PcAsk.pcToConnect(connect, listOf(laptop, desk), "pad-1", connected = false))
        assertNull(PcAsk.pcToConnect(connect, listOf(laptop, desk), "pad-2", connected = false))
        assertNull(PcAsk.pcToConnect(connect, listOf(laptop, desk), null, connected = false))
        assertNull(PcAsk.pcToConnect(connect, listOf(desk), "pad-1", connected = true))
        assertNull(PcAsk.pcToConnect(connect, emptyList(), "pad-1", connected = false))
        assertNull(PcAsk.pcToConnect(ask()!!, listOf(desk), "pad-1", connected = false))
    }
}
