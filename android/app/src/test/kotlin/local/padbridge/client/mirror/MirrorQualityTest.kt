package local.padbridge.client.mirror

import org.junit.Assert.assertEquals
import org.junit.Test

class MirrorQualityTest {
    @Test
    fun sizesKeepTheAspectAndAreEven() {
        // OnePlus Pad Go: 2408x1720 landscape, 1720x2408 portrait.
        assertEquals(1920 to 1372, MirrorQuality.BALANCED.size(2408, 1720))
        assertEquals(1372 to 1920, MirrorQuality.SMOOTH.size(1720, 2408))
        assertEquals(2408 to 1720, MirrorQuality.SHARP.size(2408, 1720))
        assertEquals(1280 to 720, MirrorQuality.BALANCED.size(1280, 720)) // never upscaled
        assertEquals(1920 to 1372, MirrorQuality.BALANCED.size(1920, 1372)) // stable on re-apply
    }
}

class GopTest {
    private fun u(key: Boolean = false, config: Boolean = false, tag: Int = 0) =
        local.padbridge.client.protocol.AccessUnit(1, tag.toLong(), byteArrayOf(tag.toByte()), key, config)

    @Test
    fun replaysConfigKeyframeAndDeltasOfTheCurrentGroup() {
        val gop = Gop(maxUnits = 4)
        assertEquals(emptyList<Long>(), gop.units().map { it.ptsUs })
        gop.add(u(config = true, tag = 1))
        gop.add(u(tag = 2)) // before any keyframe: ignored
        gop.add(u(key = true, tag = 3))
        gop.add(u(tag = 4))
        assertEquals(listOf(1L, 3L, 4L), gop.units().map { it.ptsUs })
        gop.add(u(key = true, tag = 5)) // a new group replaces the old one
        assertEquals(listOf(1L, 5L), gop.units().map { it.ptsUs })
        gop.add(u(tag = 6)); gop.add(u(tag = 7)); gop.add(u(tag = 8))
        assertEquals(false, gop.add(u(tag = 9))) // too long: dropped
        assertEquals(emptyList<Long>(), gop.units().map { it.ptsUs })
    }
}
