package local.padbridge.client.ui

import android.view.HapticFeedbackConstants
import androidx.activity.compose.BackHandler
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.scaleIn
import androidx.compose.animation.scaleOut
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.gestures.waitForUpOrCancellation
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.systemGestureExclusion
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.onClick
import androidx.compose.ui.semantics.role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import local.padbridge.client.Voice
import local.padbridge.client.protocol.TextFocus
import local.padbridge.client.ui.icons.KeyIcons

/**
 * A keyboard for one hand, next to the PC's text box that was tapped. It types on the PC and not
 * in the app, so Android's own keyboard, which fills the bottom of the screen, is not involved.
 * The PC's keyboard works all the while. Its top-left corner resizes it, its top edge moves it, and its cross closes it until the
 * next tap on a text box.
 */
@Composable
fun SmallKeyboard(ui: AppUi, actions: UiActions) {
    var closed by remember { mutableIntStateOf(-1) } // the tap whose keyboard the user closed
    val wanted = ui.textFocus?.takeIf { ui.keyboard && ui.pcVisible && it.tap != closed }
    var last by remember { mutableStateOf<TextFocus?>(null) } // for as long as it fades out
    if (wanted != null) last = wanted
    val typing = wanted != null
    LaunchedEffect(typing) { if (!typing) actions.cancelVoice() }
    BackHandler(wanted != null) { closed = ui.textFocus?.tap ?: -1 }
    BoxWithConstraints(Modifier.fillMaxSize()) {
        val focus = last ?: return@BoxWithConstraints
        val picture = ui.picture ?: return@BoxWithConstraints
        val (fullW, fullH) = with(LocalDensity.current) { WIDTH.roundToPx() to HEIGHT.roundToPx() }
        val gap = with(LocalDensity.current) { Space.l.roundToPx() }
        val (w, h) = constraints.maxWidth to constraints.maxHeight
        var size by remember { mutableFloatStateOf(ui.keyboardScale) }
        val scale = resized(size, 0f, 0f, fullW, fullH, w, h) // a phone held sideways is low
        val (width, height) = (fullW * scale).toInt() to (fullH * scale).toInt()
        var spot by remember(focus.tap, w, h) { mutableStateOf<Spot?>(null) }
        var moved by remember(focus.tap, w, h) { mutableStateOf(false) }
        var resizing by remember { mutableStateOf(false) }
        val at = spot.takeIf { moved || resizing } ?: keyboardSpot(focus.inWindow(picture), width, height, w, h, ui.tapX, gap, spot)
        LaunchedEffect(at) { spot = at }
        AnimatedVisibility(
            visible = wanted != null,
            modifier = Modifier.offset { IntOffset(at.x, at.y) },
            enter = fadeIn() + scaleIn(initialScale = 0.92f),
            exit = fadeOut() + scaleOut(targetScale = 0.92f),
        ) {
            Keyboard(
                actions,
                ui.voice,
                scale,
                onResize = { dx, dy ->
                    val next = resized(scale, dx, dy, fullW, fullH, w, h)
                    // The corner under the finger moves; the opposite one stays.
                    val from = spot ?: at
                    resizing = true
                    size = next
                    spot = from.movedBy(width - fullW * next, height - fullH * next, (fullW * next).toInt(), (fullH * next).toInt(), w, h)
                },
                onResized = {
                    actions.setKeyboardScale(size)
                    resizing = false
                    if (!moved) spot = null // back beside the text box
                },
                onMove = { dx, dy ->
                    moved = true
                    spot = (spot ?: at).movedBy(dx, dy, width, height, w, h)
                },
                onClose = { closed = focus.tap },
            )
        }
    }
}

@Composable
private fun Keyboard(
    actions: UiActions, voice: Voice?, scale: Float, onResize: (Float, Float) -> Unit, onResized: () -> Unit, onMove: (Float, Float) -> Unit, onClose: () -> Unit,
) {
    var page by remember { mutableStateOf(KeyPage.LETTERS) }
    var shift by remember { mutableStateOf(ShiftState.OFF) }
    var shiftedAt by remember { mutableLongStateOf(0L) }
    val press: (Key) -> Unit = { key ->
        when (key) {
            is Key.Char -> {
                actions.typeText(if (shift == ShiftState.OFF) key.text else key.text.uppercase())
                shift = shift.afterLetter()
            }
            is Key.Named -> actions.typeKey(key.keysym)
            is Key.Shift -> {
                val now = android.os.SystemClock.uptimeMillis()
                shift = shift.tapped(quickly = now - shiftedAt < DOUBLE_TAP_MS)
                shiftedAt = now
            }
            is Key.Go -> {
                page = key.to
                shift = ShiftState.OFF
            }
        }
    }
    Surface(
        // A finger between two keys must not reach the PC.
        Modifier.size(WIDTH * scale, HEIGHT * scale).pointerInput(Unit) { awaitEachGesture { awaitFirstDown(requireUnconsumed = false).consume() } },
        shape = RoundedCornerShape(16.dp),
        color = MaterialTheme.colorScheme.surfaceContainer,
        shadowElevation = 8.dp,
    ) {
        Column(Modifier.padding(horizontal = 4.dp).padding(bottom = 4.dp * scale)) {
            TopEdge(voice, actions::toggleVoice, scale, onResize, onResized, onMove, onClose)
            for (row in keyRows(page)) {
                Row(Modifier.fillMaxWidth().height(KEY_HEIGHT * scale), horizontalArrangement = Arrangement.Center) {
                    val side = (ROW_KEYS - row.sumOf { it.weight.toDouble() }).toFloat() / 2
                    if (side > 0.01f) Spacer(Modifier.weight(side))
                    for (key in row) KeyCap(key, shift, scale, Modifier.weight(key.weight)) { press(key) }
                    if (side > 0.01f) Spacer(Modifier.weight(side))
                }
            }
        }
    }
}

@Composable
private fun TopEdge(
    voice: Voice?, onVoice: () -> Unit, scale: Float, onResize: (Float, Float) -> Unit, onResized: () -> Unit, onMove: (Float, Float) -> Unit, onClose: () -> Unit,
) {
    val move by rememberUpdatedState(onMove)
    val resize by rememberUpdatedState(onResize)
    val done by rememberUpdatedState(onResized)
    Box(
        Modifier.fillMaxWidth().height(EDGE * scale).pointerInput(Unit) {
            detectDragGestures { change, by ->
                change.consume()
                move(by.x, by.y)
            }
        },
    ) {
        if (voice != null) {
            Text(
                voice.heard.ifEmpty { "Listening…" }.let { if (it.length > 24) "…" + it.takeLast(23) else it }, Modifier.align(Alignment.Center).padding(start = 44.dp, end = 88.dp),
                color = MaterialTheme.colorScheme.primary, fontSize = 13.sp, maxLines = 1,
            )
        } else Box(Modifier.align(Alignment.Center).size(32.dp, 4.dp).background(MaterialTheme.colorScheme.outline, CircleShape))
        Box(
            Modifier.align(Alignment.CenterStart).size(44.dp, EDGE * scale).systemGestureExclusion().pointerInput(Unit) {
                detectDragGestures(onDragEnd = { done() }, onDragCancel = { done() }) { change, by ->
                    change.consume()
                    resize(by.x, by.y)
                }
            },
            contentAlignment = Alignment.Center,
        ) { Icon(KeyIcons.Resize, "Drag to resize the keyboard", Modifier.size(16.dp), tint = MaterialTheme.colorScheme.onSurfaceVariant) }
        IconButton(onClick = onVoice, Modifier.align(Alignment.CenterEnd).padding(end = 44.dp).size(44.dp, EDGE * scale)) {
            val tint = if (voice != null) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant
            Icon(KeyIcons.Mic, if (voice != null) "Stop listening" else "Voice typing", Modifier.size(20.dp), tint = tint)
        }
        IconButton(onClick = onClose, Modifier.align(Alignment.CenterEnd).size(44.dp, EDGE * scale)) {
            Icon(Icons.Rounded.Close, "Close keyboard", Modifier.size(18.dp), tint = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

/** Types when it is touched, not when it is let go, so quick typing keeps its order. */
@Composable
private fun KeyCap(key: Key, shift: ShiftState, scale: Float, modifier: Modifier, onPress: () -> Unit) {
    val view = LocalView.current
    val press by rememberUpdatedState(onPress)
    var down by remember(key) { mutableStateOf(false) }
    LaunchedEffect(down) {
        if (!down || !repeats(key)) return@LaunchedEffect
        delay(REPEAT_AFTER_MS)
        while (true) {
            press()
            delay(REPEAT_MS)
        }
    }
    val scheme = MaterialTheme.colorScheme
    val enter = key is Key.Named && key.keysym == Keysym.ENTER
    val face = when {
        enter -> scheme.primary
        key is Key.Shift && shift != ShiftState.OFF -> scheme.secondary
        key is Key.Char -> scheme.surfaceContainerHighest
        else -> scheme.secondaryContainer
    }
    val ink = when {
        enter -> scheme.onPrimary
        key is Key.Shift && shift != ShiftState.OFF -> scheme.onSecondary
        key is Key.Char -> scheme.onSurface
        else -> scheme.onSecondaryContainer
    }
    Box(
        modifier
            .pointerInput(key) {
                awaitEachGesture {
                    awaitFirstDown().consume()
                    view.performHapticFeedback(HapticFeedbackConstants.KEYBOARD_TAP)
                    down = true
                    press()
                    try {
                        waitForUpOrCancellation()?.consume()
                    } finally {
                        down = false
                    }
                }
            }
            .clearAndSetSemantics {
                role = Role.Button
                contentDescription = describe(key, shift)
                onClick {
                    press()
                    true
                }
            }
            .padding(horizontal = 2.5.dp, vertical = 3.dp)
            .background(if (down) scheme.outline else face, if (enter) CircleShape else RoundedCornerShape(6.dp))
            .fillMaxSize(),
        contentAlignment = Alignment.Center,
    ) {
        when {
            enter -> Icon(KeyIcons.Enter, null, Modifier.size(20.dp * scale), tint = ink)
            key is Key.Named && key.keysym == Keysym.BACKSPACE -> Icon(KeyIcons.Backspace, null, Modifier.size(20.dp * scale), tint = ink)
            key is Key.Shift -> Icon(if (shift == ShiftState.LOCKED) KeyIcons.CapsLock else KeyIcons.Shift, null, Modifier.size(20.dp * scale), tint = ink)
            else -> Text(label(key, shift), color = ink, fontSize = (if (key is Key.Char) 19.sp else 14.sp) * scale, fontWeight = FontWeight.Normal, maxLines = 1)
        }
    }
}

private fun repeats(key: Key) = key is Key.Named && key.keysym in setOf(
    Keysym.BACKSPACE, Keysym.LEFT, Keysym.RIGHT, Keysym.UP, Keysym.DOWN,
)

private fun label(key: Key, shift: ShiftState): String = when (key) {
    is Key.Char -> if (shift == ShiftState.OFF) key.text else key.text.uppercase()
    is Key.Named -> key.label
    is Key.Go -> key.label
    is Key.Shift -> ""
}

private fun describe(key: Key, shift: ShiftState): String = when (key) {
    is Key.Char -> if (key.text == " ") "Space" else label(key, shift)
    is Key.Named -> when (key.keysym) {
        Keysym.LEFT -> "Left"
        Keysym.RIGHT -> "Right"
        Keysym.UP -> "Up"
        Keysym.DOWN -> "Down"
        else -> key.label
    }
    is Key.Go -> when (key.to) {
        KeyPage.LETTERS -> "Letters"
        KeyPage.NUMBERS -> "Numbers and symbols"
        KeyPage.MORE -> "More symbols"
    }
    is Key.Shift -> when (shift) {
        ShiftState.OFF -> "Shift"
        ShiftState.ONCE -> "Shift, on for one letter"
        ShiftState.LOCKED -> "Shift, locked"
    }
}

private const val ROW_KEYS = 10f
private const val DOUBLE_TAP_MS = 350L
private const val REPEAT_AFTER_MS = 400L
private const val REPEAT_MS = 50L
private val WIDTH = 344.dp // a phone's keyboard: one thumb reaches all of it
private val KEY_HEIGHT = 44.dp
private val EDGE = 28.dp
private val HEIGHT = EDGE + KEY_HEIGHT * 4 + 4.dp
