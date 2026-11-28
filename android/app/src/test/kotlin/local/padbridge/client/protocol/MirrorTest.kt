package local.padbridge.client.protocol

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class MirrorTest {
    private fun unit(key: Boolean = false, config: Boolean = false) = AccessUnit(1, 0, byteArrayOf(1), key, config)

    @Test
    fun displaysParseWithDefaults() {
        val msg = JSONObject().put("type", "displays").put(
            "displays",
            JSONArray()
                .put(JSONObject().put("id", "HDMI-1").put("name", "TCL TV").put("width", 1920).put("height", 1080).put("refresh", 60.0).put("default", true))
                .put(JSONObject().put("id", "eDP-1").put("name", "Built-in display").put("width", 1920).put("height", 1080))
                .put(JSONObject().put("name", "no id")),
        )
        val list = DisplayInfo.listFrom(msg)
        assertEquals(listOf("HDMI-1", "eDP-1"), list.map { it.id })
        assertTrue(list[0].isDefault)
        assertFalse(list[1].isDefault)
        assertEquals("TCL TV · 1920×1080", list[0].label)
    }

    @Test
    fun mirrorStatusEnds() {
        assertTrue(MirrorStatus("failed", "HDMI-1", "display disconnected").ended)
        assertTrue(MirrorStatus("stopped").ended)
        assertFalse(MirrorStatus("showing").ended)
        assertEquals("display disconnected", MirrorStatus.fromMessage(JSONObject().put("state", "failed").put("detail", "display disconnected")).detail)
    }

    @Test
    fun queueKeepsOrderAndDropsToTheNextKeyframe() {
        val q = MirrorQueue()
        q.control(JSONObject().put("type", "mirror_start"))
        assertTrue(q.offer(unit(config = true)))
        assertTrue(q.offer(unit(key = true)))
        assertTrue(q.take() is MirrorQueue.Item.Control) // mirror_start first
        repeat(MirrorQueue.MAX_UNITS - 2) { assertTrue(q.offer(unit())) }
        assertFalse(q.offer(unit())) // full: backlog dropped
        assertFalse(q.offer(unit())) // still waiting for a keyframe
        assertEquals(0, q.size())
        assertTrue(q.offer(unit(key = true)))
        assertTrue(q.offer(unit()))
        assertEquals(2, q.size())
        q.clear()
        assertEquals(0, q.size())
    }

    @Test
    fun soundOutputsParse() {
        val msg = JSONObject().put("type", "audio_outputs").put(
            "outputs",
            JSONArray()
                .put(JSONObject().put("id", "padbridge_speakers").put("name", "Tablet speakers").put("kind", "tablet"))
                .put(JSONObject().put("id", "bluez_output.X").put("name", "boAt Rockerz 400").put("kind", "bluetooth").put("default", true))
                .put(JSONObject().put("name", "no id")),
        )
        val list = SoundOutput.listFrom(msg)
        assertEquals(listOf("tablet", "bluetooth"), list.map { it.kind })
        assertEquals(listOf(false, true), list.map { it.isDefault })
    }
}
