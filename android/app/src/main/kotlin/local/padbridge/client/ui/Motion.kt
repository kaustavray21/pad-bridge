package local.padbridge.client.ui

import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.MutableTransitionState
import androidx.compose.animation.core.tween
import androidx.compose.animation.expandVertically
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.togetherWith
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color

/*
 * All movement in the app. Compose follows Android's animation scale, so with "Remove
 * animations" every change here is immediate.
 */

private const val PAGE_MS = 250
private const val LEAVE_MS = 100

/**
 * Shows the content for [target], and moves to the next one: the old fades out, the new fades
 * in while it rises a little ([rise]). The one that leaves keeps the last [state] it had, so it
 * does not change while it goes.
 */
@Composable
fun <T, S> Transition(target: T, state: S, modifier: Modifier = Modifier, rise: Boolean = true, content: @Composable (T, S) -> Unit) {
    AnimatedContent(
        target, modifier, label = "page",
        transitionSpec = {
            val enter = fadeIn(tween(PAGE_MS - LEAVE_MS, delayMillis = LEAVE_MS))
            val move = slideInVertically(tween(PAGE_MS, easing = FastOutSlowInEasing)) { it / 40 }
            (if (rise) enter + move else enter) togetherWith fadeOut(tween(LEAVE_MS))
        },
    ) { shown ->
        val last = remember { Last(state) }
        if (shown == target) last.value = state
        content(shown, last.value)
    }
}

private class Last<S>(var value: S)

/** A colour that blends into the next one when a state changes. */
@Composable
fun blended(color: Color): Color {
    val now by animateColorAsState(color, tween(PAGE_MS), label = "state colour")
    return now
}

/** A list item that opens up when it is [new], and is simply there otherwise. */
@Composable
fun Arriving(new: Boolean, content: @Composable () -> Unit) {
    val visible = remember { MutableTransitionState(!new).apply { targetState = true } }
    AnimatedVisibility(visible, enter = fadeIn(tween(PAGE_MS)) + expandVertically(tween(PAGE_MS))) { content() }
}
