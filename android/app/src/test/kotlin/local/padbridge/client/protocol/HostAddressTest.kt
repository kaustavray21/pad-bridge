package local.padbridge.client.protocol

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class HostAddressTest {
    @Test
    fun parsesWhatAPersonTypes() {
        assertEquals(HostAddress("192.168.1.4", 27201), HostAddress.parse(" 192.168.1.4 "))
        assertEquals(HostAddress("my-pc.local", 5000), HostAddress.parse("my-pc.local:5000"))
        assertEquals("192.168.1.4", HostAddress.parse("192.168.1.4").toString())
        assertEquals("pc:5000", HostAddress.parse("pc:5000").toString())
        for (bad in listOf("", "http://pc", "pc:", "pc:0", "pc:70000", "a b", "-pc")) assertNull(bad, HostAddress.parse(bad))
    }
}
