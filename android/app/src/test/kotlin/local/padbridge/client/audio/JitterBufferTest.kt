package local.padbridge.client.audio

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class JitterBufferTest {
    private fun chunk(n: Int) = ByteArray(4) { n.toByte() }

    @Test
    fun waitsForStartLevelThenPlaysInOrder() {
        val b = JitterBuffer(startBytes = 8, maxBytes = 100)
        b.offer(chunk(1))
        assertNull(b.take(10))
        b.offer(chunk(2))
        assertArrayEquals(chunk(1), b.take(10))
        assertArrayEquals(chunk(2), b.take(10))
    }

    @Test
    fun keepsPlayingWhenChunksArriveJustInTime() {
        val b = JitterBuffer(startBytes = 8, maxBytes = 100)
        b.offer(chunk(1))
        b.offer(chunk(2))
        b.take(10)
        b.take(10)
        b.offer(chunk(3))
        assertArrayEquals(chunk(3), b.take(10)) // momentarily empty is not an underrun
    }

    @Test
    fun anUnderrunBuffersUpAgain() {
        val b = JitterBuffer(startBytes = 8, maxBytes = 100)
        b.offer(chunk(1))
        b.offer(chunk(2))
        b.take(10)
        b.take(10)
        assertNull(b.take(10)) // underrun
        b.offer(chunk(3))
        assertNull(b.take(10))
        b.offer(chunk(4))
        assertArrayEquals(chunk(3), b.take(10))
    }

    @Test
    fun dropsOldestBeyondMax() {
        val b = JitterBuffer(startBytes = 4, maxBytes = 8)
        b.offer(chunk(1))
        b.offer(chunk(2))
        b.offer(chunk(3))
        assertEquals(1L, b.dropped)
        assertArrayEquals(chunk(2), b.take(10))
    }

    @Test
    fun takeWakesWhenAudioArrives() {
        val b = JitterBuffer(startBytes = 4, maxBytes = 100)
        Thread {
            Thread.sleep(50)
            b.offer(chunk(9))
        }.start()
        assertArrayEquals(chunk(9), b.take(2_000))
    }
}
