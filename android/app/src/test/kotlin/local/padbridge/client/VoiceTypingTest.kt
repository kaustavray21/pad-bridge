package local.padbridge.client

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class VoiceTypingTest {
    @Test
    fun speechIsTypedWithPlainQuotesAndASpaceAfterIt() {
        assertEquals(listOf("it's \"ok\" - yes... "), spokenText(" it’s “ok”  – yes… "))
        assertEquals(emptyList<String>(), spokenText("  "))
    }

    @Test
    fun aLongSentenceIsSentInShortPieces() {
        val long = "one two three ".repeat(20).trim()
        assertTrue(spokenText(long).all { it.length <= MAX_SPOKEN })
        assertEquals("$long ", spokenText(long).joinToString(""))
    }
}
