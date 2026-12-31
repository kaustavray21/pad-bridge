package local.padbridge.client

import org.junit.Assert.assertEquals
import org.junit.Test

class AppAnnouncerTest {
    @Test
    fun longNamesAreCutBetweenCharacters() {
        assertEquals("OnePlus Pad Go", AppAnnouncer.label("OnePlus Pad Go"))
        assertEquals("a".repeat(63), AppAnnouncer.label("a".repeat(64)))
        assertEquals("\uD83D\uDCF1".repeat(15), AppAnnouncer.label("\uD83D\uDCF1".repeat(20))) // 4 bytes each
        assertEquals("Android", AppAnnouncer.label(" "))
    }
}
