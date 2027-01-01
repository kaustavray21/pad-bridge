package local.padbridge.client

import local.padbridge.client.protocol.Credentials
import local.padbridge.client.protocol.HostAddress
import org.junit.Assert.assertEquals
import org.junit.Test

class ConnectPlanTest {
    private fun pc(n: Int, lastUsed: Long) =
        Pc(Credentials("pad-$n", ByteArray(32), ByteArray(32) { n.toByte() }), "pc$n", HostAddress("10.0.0.$n"), lastUsed)

    private fun seen(pc: Pc, ip: String) = FoundPc(pc.name, pc.hostId!!, HostAddress(ip))
    private val other = pc(1, 300)
    private val chosen = pc(2, 200)
    private val third = pc(3, 100)
    private val all = listOf(other, chosen, third)

    private fun plan(found: List<FoundPc> = emptyList(), selected: String? = "pad-2", paused: Boolean = false) =
        ConnectPlan.steps(all, found, selected, paused).map { (it.address?.host ?: "usb") to it.pcs.map(Pc::name) }

    @Test
    fun theCableThenWhereItIsSeenThenWhereItWas() {
        assertEquals(listOf("usb" to listOf("pc2"), "10.0.0.2" to listOf("pc2")), plan())
        assertEquals(
            listOf("usb" to listOf("pc2"), "10.0.0.77" to listOf("pc2"), "10.0.0.2" to listOf("pc2")),
            plan(listOf(seen(chosen, "10.0.0.77"))),
        )
    }

    /** This failed before: the PC in use restarted, and the next one that answered got the tablet. */
    @Test
    fun noOtherPcIsEverTriedWhileTheChosenOneIsAway() {
        // The others are visible, were used later, and may be on the cable.
        val visible = listOf(seen(other, "10.0.0.1"), seen(third, "10.0.0.3"))
        for (found in listOf(emptyList(), visible, visible + seen(chosen, "10.0.0.2"))) {
            assertEquals(setOf("pc2"), plan(found).flatMap { it.second }.toSet())
        }
        // The cable: only the chosen PC's key goes with it, so another PC there is refused.
        assertEquals(listOf(chosen), ConnectPlan.steps(all, visible, "pad-2").first { it.address == null }.pcs)
    }

    @Test
    fun withoutAChosenPcOrAfterDisconnectNothingIsTried() {
        val visible = all.map { seen(it, "10.0.0.9") }
        assertEquals(emptyList<Any>(), plan(visible, selected = null))
        assertEquals(emptyList<Any>(), plan(visible, selected = "forgotten"))
        assertEquals(emptyList<Any>(), plan(visible, paused = true))
    }

    @Test
    fun aPcPairedForUsbOnlyIsNotTriedOverWifi() {
        val usbOnly = Pc(Credentials("pad-9", ByteArray(32)), address = HostAddress("10.0.0.9"))
        assertEquals(listOf(ConnectPlan.Step(null, listOf(usbOnly))), ConnectPlan.steps(listOf(usbOnly), emptyList(), "pad-9"))
    }
}
