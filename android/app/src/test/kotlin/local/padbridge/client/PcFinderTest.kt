package local.padbridge.client

import local.padbridge.client.protocol.Credentials
import local.padbridge.client.protocol.HostAddress
import org.junit.Assert.assertEquals
import org.junit.Test

class PcFinderTest {
    private val id = Credentials.hostIdOf(ByteArray(32) { (0xF0 + it).toByte() })

    @Test
    fun looksForThePairedPcWhereItAnnouncesItselfFirst() {
        val mine = FoundPc("desk", "f0f1f2f3f4f5f6f7", HostAddress("192.168.1.9"))
        val other = FoundPc("laptop", "0011223344556677", HostAddress("192.168.1.8"))
        val last = HostAddress("192.168.1.4")
        assertEquals(listOf(mine.address, last), PcFinder.candidates(id, listOf(other, mine), last))
        assertEquals(listOf(last), PcFinder.candidates(id, listOf(other), last))
        assertEquals(listOf(mine.address), PcFinder.candidates(id, listOf(mine), mine.address))
        assertEquals(emptyList<HostAddress>(), PcFinder.candidates(id, emptyList(), null))
    }
}
