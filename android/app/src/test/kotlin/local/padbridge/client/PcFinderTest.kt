package local.padbridge.client

import local.padbridge.client.protocol.HostAddress
import org.junit.Assert.assertEquals
import org.junit.Test

class PcFinderTest {
    private val fingerprint = ByteArray(32) { (0xF0 + it).toByte() }

    @Test
    fun looksForThePairedPcWhereItAnnouncesItselfFirst() {
        val mine = FoundPc("desk", "f0f1f2f3f4f5f6f7", HostAddress("192.168.1.9"))
        val other = FoundPc("laptop", "0011223344556677", HostAddress("192.168.1.8"))
        val last = HostAddress("192.168.1.4")
        assertEquals(listOf(mine.address, last), PcFinder.candidates(fingerprint, listOf(other, mine), last))
        assertEquals(listOf(last), PcFinder.candidates(fingerprint, listOf(other), last))
        assertEquals(listOf(mine.address), PcFinder.candidates(fingerprint, listOf(mine), mine.address))
        assertEquals(emptyList<HostAddress>(), PcFinder.candidates(fingerprint, emptyList(), null))
    }
}
