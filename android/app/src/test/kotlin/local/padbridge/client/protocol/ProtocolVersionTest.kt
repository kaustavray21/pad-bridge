package local.padbridge.client.protocol

import java.io.File
import local.padbridge.client.MainActivity
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class ProtocolVersionTest {
    private val spec: String by lazy {
        val root = System.getProperty("padbridge.repoRoot") ?: error("padbridge.repoRoot not set")
        File(root, "protocol/PROTOCOL.md").readText()
    }

    @Test
    fun defaultPortMatchesSpec() {
        val port = Regex("""default port is \*\*(\d+)\*\*""").find(spec)?.groupValues?.get(1)
        assertEquals(ProtocolVersion.DEFAULT_PORT.toString(), port)
    }

    @Test
    fun majorVersionMatchesSpec() {
        assertTrue(spec.startsWith("# PadBridge protocol v${ProtocolVersion.MAJOR}"))
    }

    @Test
    fun statusTextShowsVersions() {
        val text = MainActivity.statusText("0.1.0-dev", ConnectionState.NotPaired)
        assertTrue(text.contains("PadBridge 0.1.0-dev"))
        assertTrue(text.contains("protocol 1.0"))
        assertTrue(text.contains("padbridge pair"))
    }
}
