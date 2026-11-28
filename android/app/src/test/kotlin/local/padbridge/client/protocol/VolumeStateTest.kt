package local.padbridge.client.protocol

import local.padbridge.client.VolumePanel
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Test

class VolumeStateTest {
    @Test
    fun parsesAndClampsHostState() {
        val msg = JSONObject().put("type", "volume_state").put("level", 0.284).put("muted", true).put("device", "Bar")
        assertEquals(VolumeState(0.284, true, "Bar"), VolumeState.fromMessage(msg))
        assertEquals(28, VolumeState.fromMessage(msg).percent)
        assertEquals(1.0, VolumeState.fromMessage(JSONObject().put("level", 3)).level, 0.0)
        assertEquals(0.0, VolumeState.fromMessage(JSONObject()).level, 0.0)
    }

    @Test
    fun keyStepsSnapToTheGrid() {
        assertEquals(0.30, VolumeState.stepped(0.28, up = true), 1e-9)
        assertEquals(0.25, VolumeState.stepped(0.28, up = false), 1e-9)
        assertEquals(0.35, VolumeState.stepped(0.30, up = true), 1e-9)
        assertEquals(0.25, VolumeState.stepped(0.30, up = false), 1e-9)
        assertEquals(1.0, VolumeState.stepped(0.98, up = true), 1e-9)
        assertEquals(1.0, VolumeState.stepped(1.0, up = true), 1e-9)
        assertEquals(0.0, VolumeState.stepped(0.02, up = false), 1e-9)
        assertEquals(0.0, VolumeState.stepped(0.0, up = false), 1e-9)
    }

    @Test
    fun panelText() {
        assertEquals("45% · Bar", VolumePanel.text(VolumeState(0.45, false, "Bar")))
        assertEquals("PC muted", VolumePanel.text(VolumeState(0.45, true)))
    }
}
