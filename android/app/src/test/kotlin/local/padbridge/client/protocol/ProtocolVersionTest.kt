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
        assertTrue(text.contains("protocol 1.8"))
        assertTrue(text.contains("Connect wirelessly"))
    }

    @Test
    fun statusTextShowsEveryHostComponent() {
        val status = HostStatus(
            mapOf(
                "display" to ComponentStatus("ok", "virtual monitor EXT-1"),
                "capture" to ComponentStatus("restarting", "PipeWire renegotiation"),
                "encoder" to ComponentStatus("ok", "", "vah264enc"),
                "input" to ComponentStatus("unavailable", "not implemented yet (P1.9)"),
            ),
        )
        val state = ConnectionState.Connected(
            Session("abcdef0123", 0, setOf("video.h264", "input.touch"), "pad-01"),
            status,
            rttMs = 2.04,
        )
        val text = MainActivity.statusText("0.1.0-dev", state)
        assertTrue(text, text.contains("connected · session abcdef01 · rtt 2.0 ms"))
        assertTrue(text, text.contains("display  ok"))
        assertTrue(text, text.contains("capture  restarting"))
        assertTrue(text, text.contains("encoder  ok (vah264enc)"))
        assertTrue(text, text.contains("input    unavailable"))
        assertTrue(text, text.contains("not implemented yet (P1.9)"))
        assertTrue(text, text.contains("caps     input.touch, video.h264"))
    }
}
