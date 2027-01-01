package local.padbridge.client

import local.padbridge.client.protocol.Credentials
import local.padbridge.client.protocol.HostAddress
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class PcBookTest {
    private fun creds(keyId: String, pc: Int?) = Credentials(keyId, ByteArray(32) { 1 }, pc?.let { n -> ByteArray(32) { n.toByte() } })
    private val desk = Pc(creds("pad-1", 1), "desk", HostAddress("192.168.1.4"), 10)
    private val laptop = Pc(creds("pad-2", 2), "laptop", auto = false)

    @Test
    fun aSecondPcKeepsTheFirst() {
        assertEquals(listOf("pad-1", "pad-2"), PcBook.add(listOf(desk), laptop).map { it.keyId })
    }

    @Test
    fun pairingAgainReplacesOnlyThatPcAndKeepsWhatIsKnown() {
        val again = PcBook.add(listOf(desk, laptop), Pc(creds("pad-3", 1)))
        assertEquals(listOf("pad-2", "pad-3"), again.map { it.keyId })
        assertEquals("desk" to HostAddress("192.168.1.4"), again.last().let { it.name to it.address })
        assertEquals(listOf(false, true), again.map { it.auto }) // the user's choice stays
        assertEquals("pad-1", PcBook.replacedBy(listOf(desk, laptop), desk.hostId!!))
        assertNull(PcBook.replacedBy(listOf(laptop), desk.hostId!!))
    }

    @Test
    fun aSessionTeachesTheNameAddressAndIdentity() {
        val usbOnly = Pc(creds("pad-4", null))
        val (first, second) = PcBook.used(listOf(desk, usbOnly), "pad-4", "a".repeat(16), "tower", HostAddress("10.0.0.2"), 99)
        assertEquals(desk, first)
        assertEquals(listOf("a".repeat(16), "tower", HostAddress("10.0.0.2"), 99L), listOf(second.hostId, second.name, second.address, second.lastUsed))
        // An older PC says nothing: keep what is known.
        val kept = PcBook.used(listOf(desk), "pad-1", null, null, null, 11).single()
        assertEquals(desk.copy(lastUsed = 11), kept)
    }

    @Test
    fun theListSurvivesStorage() {
        val usbOnly = Pc(Credentials("pad-4", ByteArray(32) { 4 }, null, "b".repeat(16)))
        val read = PcBook.fromJson(PcBook.toJson(listOf(desk, usbOnly)))
        assertEquals(listOf("pad-1", "pad-4"), read.map { it.keyId })
        assertArrayEquals(desk.credentials.fingerprint, read[0].credentials.fingerprint)
        assertEquals(listOf(desk.name, desk.address, desk.lastUsed), read[0].let { listOf(it.name, it.address, it.lastUsed) })
        assertArrayEquals(usbOnly.credentials.key, read[1].credentials.key)
        assertEquals("b".repeat(16), read[1].hostId)
        assertNull(read[1].credentials.fingerprint)
        assertEquals(listOf(true, false), PcBook.fromJson(PcBook.toJson(listOf(desk, laptop))).map { it.auto })
    }

    @Test
    fun damagedEntriesDoNotTakeTheOthersWithThem() {
        val text = PcBook.toJson(listOf(desk)).dropLast(1) + """,{"key_id":"x"},3]"""
        assertEquals(listOf("pad-1"), PcBook.fromJson(text).map { it.keyId })
        assertEquals(emptyList<Pc>(), PcBook.fromJson("{"))
    }

    @Test
    fun pairingWithACodeSelectsThePcButPairingOverUsbOnlyFillsAnEmptyPlace() {
        val tv = Pc(creds("pad-3", 3), "tv")
        val two = listOf(desk, laptop)
        assertEquals("pad-3", PcBook.selectedAfter(two, desk.keyId, tv, chosen = true))
        assertEquals(desk.keyId, PcBook.selectedAfter(two, desk.keyId, tv, chosen = false))
        assertEquals("pad-3", PcBook.selectedAfter(two, null, tv, chosen = false))
        assertEquals("pad-3", PcBook.selectedAfter(two, "forgotten", tv, chosen = false))
        // The chosen PC got a new key: it is still the chosen one.
        assertEquals("pad-9", PcBook.selectedAfter(two, laptop.keyId, Pc(creds("pad-9", 2)), chosen = false))
    }

    @Test
    fun theUpdateSelectsThePcUsedLastAmongThoseThatConnectedByThemselves() {
        fun pc(n: Int, used: Long, auto: Boolean = true) = Pc(creds("k$n", n), lastUsed = used, auto = auto)
        assertEquals("k2", PcBook.firstSelected(listOf(pc(1, 5), pc(2, 9), pc(3, 99, auto = false))))
        assertEquals("k2", PcBook.firstSelected(listOf(pc(1, 0), pc(2, 0)))) // never used: the newest
        assertEquals(null, PcBook.firstSelected(listOf(pc(3, 99, auto = false))))
        assertEquals(null, PcBook.firstSelected(emptyList()))
    }
}
