package local.padbridge.client.ui

import android.view.accessibility.AccessibilityManager
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInHorizontally
import androidx.compose.animation.slideOutHorizontally
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.systemGestureExclusion
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.VolumeOff
import androidx.compose.material.icons.automirrored.rounded.VolumeUp
import androidx.compose.material.icons.rounded.Devices
import androidx.compose.material.icons.rounded.Home
import androidx.compose.material.icons.rounded.LinkOff
import androidx.compose.material.icons.rounded.Tune
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.FilledTonalIconButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Slider
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.delay
import local.padbridge.client.PcAsk

/**
 * Over the PC picture: one small button in the bottom-left corner (the least used part of
 * a desktop). It opens a sheet with sound, volume, and the way back Home. While the picture
 * is up the button slides away after [HIDE_AFTER_MS], leaving a thin line at the edge that a
 * tap or a drag pulls back out. Everything else on screen goes to the PC.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ExtendControls(ui: AppUi, actions: UiActions) {
    var open by rememberSaveable { mutableStateOf(false) }
    var pulledOut by remember { mutableStateOf(true) }
    // Nothing to uncover without a picture, and a screen reader needs a control that stays put.
    val canHide = ui.pcVisible && !touchExplorationEnabled()
    LaunchedEffect(canHide, open, pulledOut) {
        if (!canHide) pulledOut = true
        if (canHide && !open && pulledOut) {
            delay(HIDE_AFTER_MS)
            pulledOut = false
        }
    }
    val shown = pulledOut || !canHide
    Box(Modifier.fillMaxSize()) {
        AnimatedVisibility(
            visible = !shown,
            modifier = Modifier.align(Alignment.BottomStart),
            enter = fadeIn(),
            exit = fadeOut(),
        ) { EdgeLine { pulledOut = true } }
        AnimatedVisibility(
            visible = shown,
            modifier = Modifier.align(Alignment.BottomStart),
            enter = slideInHorizontally { -it } + fadeIn(),
            exit = slideOutHorizontally { -it } + fadeOut(),
        ) {
            FilledTonalIconButton(
                onClick = { open = true },
                modifier = Modifier.padding(12.dp).size(44.dp).alpha(0.7f),
                colors = IconButtonDefaults.filledTonalIconButtonColors(),
            ) { Icon(Icons.Rounded.Tune, "PadBridge controls") }
        }
    }
    if (!open) return
    ModalBottomSheet(onDismissRequest = { open = false }, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.fillMaxWidth().padding(horizontal = Space.xl).padding(bottom = Space.xxl), verticalArrangement = Arrangement.spacedBy(Space.m)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("Extending the PC", style = MaterialTheme.typography.titleLarge, modifier = Modifier.weight(1f))
                StatusChip(ui.state)
            }
            ui.volume?.let { v ->
                SectionTitle("PC volume")
                Row(verticalAlignment = Alignment.CenterVertically) {
                    IconButton(onClick = actions::toggleMute) {
                        Icon(if (v.muted) Icons.AutoMirrored.Rounded.VolumeOff else Icons.AutoMirrored.Rounded.VolumeUp, "Mute")
                    }
                    Slider(value = v.level.toFloat(), onValueChange = { actions.setVolume(it.toDouble()) }, modifier = Modifier.weight(1f))
                    Spacer(Modifier.width(12.dp))
                    Text(if (v.muted) "muted" else "${v.percent}%", Modifier.width(56.dp))
                }
            }
            SectionTitle("PC sound plays on")
            SoundChooser(ui.soundOutputs) { actions.chooseSound(it) }
            Row(
                Modifier.fillMaxWidth().toggleable(ui.keepStats, role = Role.Switch, onValueChange = actions::setKeepStats),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text("Show connection details", Modifier.weight(1f))
                Switch(checked = ui.keepStats, onCheckedChange = null)
            }
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                FilledTonalButton(onClick = { open = false; actions.goHome() }) {
                    Icon(Icons.Rounded.Home, null)
                    Spacer(Modifier.width(8.dp))
                    Text("Change mode")
                }
                val connected = ui.connected != null
                OutlinedButton(onClick = { open = false; if (connected) actions.disconnect() else actions.openDevices() }) {
                    Icon(if (connected) Icons.Rounded.LinkOff else Icons.Rounded.Devices, null, Modifier.size(18.dp))
                    Spacer(Modifier.width(8.dp))
                    Text(if (connected) "Disconnect" else "Devices")
                }
            }
        }
    }
}

/** The hidden button's line: thin to look at, wider to touch, and kept out of the Back swipe. */
@Composable
private fun EdgeLine(onPull: () -> Unit) {
    Box(
        Modifier
            .padding(bottom = 4.dp)
            .size(width = 24.dp, height = 72.dp)
            .systemGestureExclusion()
            .pointerInput(Unit) { detectHorizontalDragGestures { _, dx -> if (dx > 0) onPull() } }
            .clickable(interactionSource = null, indication = null, onClickLabel = "Show PadBridge controls", onClick = onPull),
        contentAlignment = Alignment.CenterStart,
    ) {
        Box(
            Modifier
                .padding(start = 2.dp)
                .size(width = 4.dp, height = 48.dp)
                .background(Color.White.copy(alpha = 0.55f), CircleShape)
                .border(0.5.dp, Color.Black.copy(alpha = 0.4f), CircleShape),
        )
    }
}

@Composable
private fun touchExplorationEnabled(): Boolean {
    val manager = LocalContext.current.getSystemService(AccessibilityManager::class.java)
    var enabled by remember { mutableStateOf(manager.isTouchExplorationEnabled) }
    DisposableEffect(manager) {
        val listener = AccessibilityManager.TouchExplorationStateChangeListener { enabled = it }
        manager.addTouchExplorationStateChangeListener(listener)
        onDispose { manager.removeTouchExplorationStateChangeListener(listener) }
    }
    return enabled
}

private const val HIDE_AFTER_MS = 4_000L

/** The whole app UI for the current page. */
@Composable
fun PadBridgeApp(ui: AppUi, actions: UiActions) {
    // Nothing bright belongs next to the picture, so its controls are dark in every theme.
    PadBridgeTheme(if (ui.screen == Screen.EXTEND) ThemeChoice.DARK else ui.theme) {
        when (ui.screen) {
            Screen.EXTEND -> ExtendControls(ui, actions)
            else -> WithSidePanel(ui, actions) {
                when (ui.screen) {
                    Screen.DEVICES -> DevicesScreen(ui, actions)
                    Screen.SETTINGS -> SettingsScreen(ui, actions)
                    Screen.MIRRORING -> if (ui.mirror != null) MirrorScreen(ui, actions) else HomeScreen(ui, actions)
                    Screen.SECOND_SCREEN -> SecondScreenPage(ui, actions)
                    else -> HomeScreen(ui, actions)
                }
            }
        }
        ui.pairAsk?.let { PairAskDialog(it, actions) }
    }
}

/** Only a question: nothing pairs before the same code is confirmed on both screens. */
@Composable
private fun PairAskDialog(ask: PcAsk, actions: UiActions) = AlertDialog(
    onDismissRequest = { actions.answerAsk(false) },
    title = { Text("Pair with ${ask.pcName}?") },
    text = { Text("This PC (${ask.address}) asks to connect. Continue only if you started this on the PC.") },
    confirmButton = { Button(onClick = { actions.answerAsk(true) }) { Text("Pair") } },
    dismissButton = { TextButton(onClick = { actions.answerAsk(false) }) { Text("Not now") } },
)
