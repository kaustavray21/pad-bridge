package local.padbridge.client.protocol

import java.io.File
import local.padbridge.client.protocol.Vectors.hex
import org.json.JSONObject
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class VideoTest {
    private val vectors = JSONObject(File(Vectors.root, "protocol/test-vectors/v1/video.json").readText())

    @Test
    fun reassemblesSharedVectors() {
        val cases = vectors.getJSONArray("access_units")
        for (i in 0 until cases.length()) {
            val c = cases.getJSONObject(i)
            val decoder = FrameDecoder()
            val r = Reassembler()
            val frames = c.getJSONArray("frames_hex")
            val units = (0 until frames.length()).flatMap { decoder.feed(hex(frames.getString(it))) }.mapNotNull { r.push(it) }
            val name = c.getString("name")
            assertEquals(name, 1, units.size)
            val au = units.single()
            assertArrayEquals(name, hex(c.getString("data_hex")), au.data)
            assertEquals(name, c.getLong("stream_epoch"), au.streamEpoch)
            assertEquals(name, c.getLong("pts_us"), au.ptsUs)
            assertEquals(name, c.getBoolean("keyframe"), au.keyframe)
            assertEquals(name, c.getBoolean("config_only"), au.configOnly)
        }
    }

    @Test
    fun brokenUnitsAreDiscardedAndNextUnitSurvives() {
        val c = vectors.getJSONArray("access_units").getJSONObject(1) // three chunks
        val frames = c.getJSONArray("frames_hex").let { a -> (0 until a.length()).flatMap { FrameDecoder().feed(hex(a.getString(it))) } }
        val r = Reassembler()
        assertNull(r.push(frames[0]))
        assertNull(r.push(frames[1])) // LAST never arrives
        val single = vectors.getJSONArray("access_units").getJSONObject(0).getJSONArray("frames_hex").getString(0)
        assertTrue(r.push(FrameDecoder().feed(hex(single)).single())!!.keyframe)
        assertEquals(1, r.discarded)
        assertNull(r.push(frames[2])) // orphan continuation
        assertEquals(2, r.discarded)
    }

    @Test
    fun shortSubheaderIsFatal() {
        val e = assertThrows(ProtocolException::class.java) {
            Reassembler().push(Frame(Channel.VIDEO, ByteArray(5), Framing.FLAG_FIRST or Framing.FLAG_LAST))
        }
        assertEquals("malformed_frame", e.code)
    }

    @Test
    fun streamConfigParsing() {
        val ok = JSONObject().put("type", "stream_config").put("stream_epoch", 2).put("codec", "h264")
            .put("width", 1280).put("height", 720).put("fps", 30).put("encoder", "vah264enc")
        assertEquals(StreamConfig(2, 1280, 720, 30, "vah264enc"), StreamConfig.fromMessage(ok))
        assertThrows(ProtocolException::class.java) { StreamConfig.fromMessage(ok.put("codec", "vp9")) }
    }

    @Test
    fun chunkerMatchesTheHostByteForByte() {
        val cases = vectors.getJSONArray("access_units")
        for (i in 0 until cases.length()) {
            val c = cases.getJSONObject(i)
            val unit = AccessUnit(
                c.getLong("stream_epoch"), c.getLong("pts_us"), hex(c.getString("data_hex")),
                c.getBoolean("keyframe"), c.getBoolean("config_only"),
            )
            val frames = Chunker.chunk(unit, Channel.VIDEO, c.getInt("max_chunk"))
            val expected = c.getJSONArray("frames_hex")
            assertEquals(c.getString("name"), expected.length(), frames.size)
            frames.forEachIndexed { n, f ->
                assertArrayEquals(c.getString("name"), hex(expected.getString(n)), Framing.encode(f))
            }
        }
    }

    @Test
    fun mirrorChunksRoundTripOnChannel4() {
        val unit = AccessUnit(9, 42, ByteArray(150_000) { (it % 251).toByte() }, keyframe = true, configOnly = false)
        val frames = Chunker.chunk(unit)
        assertTrue(frames.all { it.channel == Channel.MIRROR && it.payload.size <= 65_536 })
        val wire = frames.map { Framing.encode(it) }.reduce { a, b -> a + b }
        val r = Reassembler(Channel.MIRROR)
        val out = FrameDecoder().feed(wire).mapNotNull { r.push(it) }.single()
        assertArrayEquals(unit.data, out.data)
        assertEquals(9L, out.streamEpoch)
        assertTrue(out.keyframe)
    }
}
