package local.padbridge.client.ui

import local.padbridge.client.protocol.Box

/** One key. [weight] is its width, where a letter is 1. */
sealed interface Key {
    val weight: Float

    data class Char(val text: String, override val weight: Float = 1f) : Key
    /** A key without a character; [keysym] is its X11 name (PROTOCOL.md §8). */
    data class Named(val label: String, val keysym: Int, override val weight: Float = 1f) : Key
    data class Shift(override val weight: Float = 1.5f) : Key
    data class Go(val to: KeyPage, val label: String, override val weight: Float = 1.5f) : Key
}

enum class KeyPage { LETTERS, NUMBERS, MORE }

enum class ShiftState {
    OFF, ONCE, LOCKED;

    /** Like Gboard: a tap is for one letter, a second tap right after it stays on. */
    fun tapped(quickly: Boolean): ShiftState = when (this) {
        OFF -> ONCE
        ONCE -> if (quickly) LOCKED else OFF
        LOCKED -> OFF
    }

    fun afterLetter(): ShiftState = if (this == ONCE) OFF else this
}

object Keysym {
    const val BACKSPACE = 0xFF08
    const val TAB = 0xFF09
    const val ENTER = 0xFF0D
    const val ESCAPE = 0xFF1B
    const val LEFT = 0xFF51
    const val UP = 0xFF52
    const val RIGHT = 0xFF53
    const val DOWN = 0xFF54
}

private val backspace = Key.Named("Backspace", Keysym.BACKSPACE, 1.5f)
private fun chars(keys: String) = keys.map { Key.Char(it.toString()) }
private fun lastRow(go: Key) = listOf(go, Key.Char(","), Key.Char(" ", 4.5f), Key.Char("."), Key.Named("Enter", Keysym.ENTER, 1.5f))

/** The rows of a page: letters as on Gboard, and every other character of a plain PC keyboard. */
fun keyRows(page: KeyPage): List<List<Key>> = when (page) {
    KeyPage.LETTERS -> listOf(
        chars("qwertyuiop"),
        chars("asdfghjkl"),
        listOf(Key.Shift()) + chars("zxcvbnm") + backspace,
        lastRow(Key.Go(KeyPage.NUMBERS, "?123")),
    )
    KeyPage.NUMBERS -> listOf(
        chars("1234567890"),
        chars("@#$&_-+()/"),
        listOf(Key.Go(KeyPage.MORE, "=\\<")) + chars("*\"':;!?") + backspace,
        lastRow(Key.Go(KeyPage.LETTERS, "ABC")),
    )
    KeyPage.MORE -> listOf(
        chars("~`|^%=\\<>"),
        chars("{}[]") + listOf(
            Key.Named("←", Keysym.LEFT), Key.Named("↑", Keysym.UP), Key.Named("↓", Keysym.DOWN), Key.Named("→", Keysym.RIGHT),
        ),
        listOf(Key.Go(KeyPage.NUMBERS, "?123"), Key.Named("Esc", Keysym.ESCAPE, 2f), Key.Named("Tab", Keysym.TAB, 2f), backspace),
        lastRow(Key.Go(KeyPage.LETTERS, "ABC")),
    )
}

data class Spot(val x: Int, val y: Int)

/**
 * Where the keyboard goes, in window pixels: just below [field] and under the finger that tapped
 * at [tapX], above it where there is no room, and always inside the window. It stays [now] as
 * long as it does not cover the field, so that it does not jump while the cursor moves.
 */
fun keyboardSpot(field: Box, width: Int, height: Int, windowW: Int, windowH: Int, tapX: Int, gap: Int, now: Spot? = null): Spot {
    if (now != null && (now.y >= field.y + field.h || now.y + height <= field.y)) return now
    val x = (tapX - width / 2).coerceIn(gap, maxOf(gap, windowW - width - gap))
    val below = field.y + field.h + gap
    val above = field.y - gap - height
    val y = when {
        below + height + gap <= windowH -> below
        above >= 0 -> above
        else -> maxOf(0, windowH - height - gap)
    }
    return Spot(x, y)
}

/** How large the keyboard may be, as a factor of its normal size. */
const val MIN_KEYBOARD = 0.75f
const val MAX_KEYBOARD = 1.8f

/**
 * The size after a drag of the top-left corner by [dx], [dy]: outwards is larger. It keeps its
 * shape, and [width] and [height] are those of the normal size. It always fits the window.
 */
fun resized(scale: Float, dx: Float, dy: Float, width: Int, height: Int, windowW: Int, windowH: Int): Float {
    val most = minOf(MAX_KEYBOARD, windowW.toFloat() / width, windowH.toFloat() / height)
    return (scale - (dx / width + dy / height) / 2).coerceIn(minOf(MIN_KEYBOARD, most), most)
}

/** Moved by the user, but never out of reach. */
fun Spot.movedBy(dx: Float, dy: Float, width: Int, height: Int, windowW: Int, windowH: Int) =
    Spot((x + dx.toInt()).coerceIn(0, maxOf(0, windowW - width)), (y + dy.toInt()).coerceIn(0, maxOf(0, windowH - height)))
