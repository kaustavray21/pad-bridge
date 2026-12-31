package local.padbridge.client

import local.padbridge.client.protocol.Credentials
import local.padbridge.client.protocol.HostAddress
import org.junit.Assert.assertEquals
import org.junit.Test

class ConnectPlanTest {
    private fun pc(n: Int, lastUsed: Long, auto: Boolean = true) =
        Pc(Credentials("pad-$n", ByteArray(32), ByteArray(32) { n.toByte() }), "pc$n", HostAddress("10.0.0.$n"), lastUsed, auto)

    private fun seen(pc: Pc, ip: String) = FoundPc(pc.name, pc.hostId!!, HostAddress(ip))
    private val old = pc(1, 100)
    private val latest = pc(2, 200)
    private val manual = pc(3, 300, auto = false)
    private val all = listOf(old, latest, manual)

    private fun plan(found: List<FoundPc> = emptyList(), chosen: String? = null, paused: Boolean = false) =
        ConnectPlan.steps(all, found, chosen, paused).map { (it.address?.host ?: "usb") to it.pcs.map(Pc::name) }

    @Test
    fun cableThenLatestThenOthersThatAreVisible() {
        assertEquals(listOf("usb" to listOf("pc2", "pc1"), "10.0.0.2" to listOf("pc2")), plan())
        assertEquals(
            listOf("usb" to listOf("pc2", "pc1"), "10.0.0.2" to listOf("pc2"), "10.0.0.77" to listOf("pc1")),
            plan(listOf(seen(old, "10.0.0.77"), seen(manual, "10.0.0.3"))),
        )
    }

    @Test
    fun theUsersChoiceComesFirstEvenWithoutAutomaticConnection() {
        assertEquals(
            listOf("usb" to listOf("pc3"), "10.0.0.3" to listOf("pc3"), "usb" to listOf("pc2", "pc1"), "10.0.0.2" to listOf("pc2")),
            plan(chosen = "pad-3"),
        )
    }

    @Test
    fun nothingConnectsAfterDisconnect() {
        assertEquals(emptyList<Any>(), plan(listOf(seen(latest, "10.0.0.2")), paused = true))
        assertEquals(emptyList<Any>(), ConnectPlan.steps(listOf(manual), listOf(seen(manual, "10.0.0.3"))))
    }

    @Test
    fun aPcPairedForUsbOnlyIsNotTriedOverWifi() {
        val usbOnly = Pc(Credentials("pad-9", ByteArray(32)), address = HostAddress("10.0.0.9"))
        assertEquals(listOf(ConnectPlan.Step(null, listOf(usbOnly))), ConnectPlan.steps(listOf(usbOnly), emptyList()))
    }
}
