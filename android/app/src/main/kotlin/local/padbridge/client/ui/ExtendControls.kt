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
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.systemGestureExclusion
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Home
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
import androidx.compose.runtime.CompositionLocalProvider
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
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.delay
import local.padbridge.client.PcAsk
import local.padbridge.client.ui.icons.Devices
import local.padbridge.client.ui.icons.LinkOff
import local.padbridge.client.ui.icons.Tune
import local.padbridge.client.ui.icons.VolumeOff
import local.padbridge.client.ui.icons.VolumeUp

/**
 * Over the PC picture: one small button in the bottom-left corner (the least used part of
 * a desktop). It opens a sheet with sound, volume, and the way back Home. While the picture
 * is up the button slides away after [HIDE_AFTER_MS], leaving a thin line in its place: a
 * tap there brings it back. Everything else on screen goes to the PC.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ExtendControls(ui: AppUi, actions: UiActions) {
    var open by rememberSaveable { mutableStateOf(false) }
    var buttonOut by remember { mutableStateOf(true) }
    // Nothing to uncover without a picture, and a screen reader needs a control that stays put.
    val canHide = ui.pcVisible && !touchExplorationEnabled()
    LaunchedEffect(canHide, open, buttonOut) {
        if (!canHide) buttonOut = true
        if (canHide && !open && buttonOut) {
            delay(HIDE_AFTER_MS)
            buttonOut = false
        }
    }
    val shown = buttonOut || !canHide
    SmallKeyboard(ui, actions)
    Box(Modifier.fillMaxSize()) {
        ui.waitingFor?.let { WaitingFor(it, actions::openDevices, Modifier.align(Alignment.Center)) }
        AnimatedVisibility(
            visible = !shown,
            modifier = Modifier.align(Alignment.BottomStart),
            enter = fadeIn(),
            exit = fadeOut(),
        ) { HiddenLine { buttonOut = true } }
        AnimatedVisibility(
            visible = shown,
            modifier = Modifier.align(Alignment.BottomStart),
            enter = slideInHorizontally { -it } + fadeIn(),
            exit = slideOutHorizontally { -it } + fadeOut(),
        ) {
            FilledTonalIconButton(
                onClick = { open = true },
                modifier = Modifier.size(BUTTON_AREA).padding(12.dp).alpha(0.7f),
                colors = IconButtonDefaults.filledTonalIconButtonColors(),
            ) { Icon(Icons.Rounded.Tune, "Konkatter controls") }
        }
    }
    if (!open) return
    ModalBottomSheet(onDismissRequest = { open = false }, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        ControlsSheet(ui, actions) { open = false }
    }
}

/** Instead of the picture: the tablet keeps to one PC, so say which one is missing. */
@Composable
private fun WaitingFor(pc: String, chooseAnother: () -> Unit, modifier: Modifier) =
    Column(modifier.padding(Space.xl), Arrangement.spacedBy(Space.l), Alignment.CenterHorizontally) {
        Text("Waiting for $pc", style = MaterialTheme.typography.headlineSmall, color = MaterialTheme.colorScheme.onBackground)
        FilledTonalButton(onClick = chooseAnother) { Text(CHOOSE_ANOTHER) }
    }

/** Everything in the sheet. It scrolls, because a phone held sideways is too low for it. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun ControlsSheet(ui: AppUi, actions: UiActions, close: () -> Unit) {
    Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = Space.xl).padding(bottom = Space.xxl), verticalArrangement = Arrangement.spacedBy(Space.m)) {
        FlowRow(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalArrangement = Arrangement.spacedBy(Space.s)) {
            Text("Extending the PC", Modifier.align(Alignment.CenterVertically), style = MaterialTheme.typography.titleLarge)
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
        if (ui.can("video.camera")) CameraChooser(ui, actions)
        if (ui.can("input.text_focus")) KeyboardSwitch(ui.keyboard, actions)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.m)) {
            FilledTonalButton(onClick = { close(); actions.goHome() }) {
                Icon(Icons.Rounded.Home, null)
                Spacer(Modifier.width(8.dp))
                Text("Change mode")
            }
            val connected = ui.connected != null
            OutlinedButton(onClick = { close(); if (connected) actions.disconnect() else actions.openDevices() }) {
                Icon(if (connected) Icons.Rounded.LinkOff else Icons.Rounded.Devices, null, Modifier.size(18.dp))
                Spacer(Modifier.width(8.dp))
                Text(if (connected) "Disconnect" else "Devices")
            }
        }
    }
}

/** This device's camera as a camera of the PC. */
@Composable
fun CameraChooser(ui: AppUi, actions: UiActions) = Column(verticalArrangement = Arrangement.spacedBy(Space.s)) {
    SectionTitle("Camera for the PC")
    Choice(CameraUse.entries.map { it to it.label }, ui.camera, actions::useCamera)
    Text(
        when {
            ui.camera == CameraUse.OFF -> "Meeting apps on the PC can use this device's camera."
            ui.camera == CameraUse.AUTO && ui.connected?.cameraWanted != true -> "The front camera turns on when an app on the PC uses it."
            ui.connected?.camera?.state == "showing" -> "On. The PC lists it as “Konkatter Tablet”. It stops when you leave this app."
            else -> "Starting…"
        },
        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
    )
}

@Composable
fun KeyboardSwitch(on: Boolean, actions: UiActions) = Row(
    Modifier.fillMaxWidth().toggleable(on, role = Role.Switch, onValueChange = actions::setKeyboard),
    verticalAlignment = Alignment.CenterVertically,
) {
    Text("Keyboard when a text box is tapped", Modifier.weight(1f))
    Switch(checked = on, onCheckedChange = null)
}

/**
 * The hidden button's line: thin to look at, but a tap anywhere the button was brings it back.
 * It stands in the middle of that place, not at the edge: OxygenOS drops the first tap within
 * 24 dp of the edge. Kept out of the Back swipe, so that a finger that moves a little does not
 * leave the page.
 */
@Composable
private fun HiddenLine(onTap: () -> Unit) {
    Box(
        Modifier
            .size(BUTTON_AREA)
            .systemGestureExclusion()
            .clickable(interactionSource = null, indication = null, onClickLabel = "Show Konkatter controls", onClick = onTap),
        contentAlignment = Alignment.Center,
    ) {
        Box(
            Modifier
                .size(width = 4.dp, height = 32.dp)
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
private val BUTTON_AREA = 68.dp // the 44 dp button and the space around it

/** The whole app UI for the current page. */
@Composable
fun PadBridgeApp(ui: AppUi, actions: UiActions) {
    val device = if (LocalConfiguration.current.smallestScreenWidthDp >= 600) "tablet" else "phone"
    CompositionLocalProvider(LocalDevice provides device) {
        Transition(ui.screen == Screen.EXTEND, ui, rise = false) { extend, shown ->
            // Nothing bright belongs next to the picture, so its controls are dark in every theme.
            PadBridgeTheme(if (extend) ThemeChoice.DARK else shown.theme) {
                if (extend) ExtendControls(shown, actions) else WithSidePanel(shown, actions) { Pages(shown, actions) }
            }
        }
        PadBridgeTheme(if (ui.screen == Screen.EXTEND) ThemeChoice.DARK else ui.theme) {
            ui.ask?.let { if (it.action == PcAsk.PAIR) PairAskDialog(it, actions) else UseAskDialog(it, ui.chosenPc, actions) }
        }
    }
}

@Composable
private fun Pages(ui: AppUi, actions: UiActions) {
    val page = if (ui.screen == Screen.MIRRORING && ui.mirror == null) Screen.HOME else ui.screen
    // The colour of the pages behind them: a page that fades would show the black under the app.
    Transition(page, ui, Modifier.fillMaxSize().background(MaterialTheme.colorScheme.surface)) { shown, state ->
        when (shown) {
            Screen.DEVICES -> DevicesScreen(state, actions)
            Screen.SETTINGS -> SettingsScreen(state, actions)
            Screen.MIRRORING -> MirrorScreen(state, actions)
            Screen.SECOND_SCREEN -> SecondScreenPage(state, actions)
            else -> HomeScreen(state, actions)
        }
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

/** The tablet belongs to one PC, and only its user gives it to another. */
@Composable
private fun UseAskDialog(ask: PcAsk, chosen: String?, actions: UiActions) = AlertDialog(
    onDismissRequest = { actions.answerAsk(false) },
    title = { Text(useQuestion(ask.pcName, chosen)) },
    text = { Text("${ask.pcName} asks for this ${LocalDevice.current}. It then stays with that PC until you choose another one.") },
    confirmButton = { Button(onClick = { actions.answerAsk(true) }) { Text("Use ${ask.pcName}") } },
    dismissButton = { TextButton(onClick = { actions.answerAsk(false) }) { Text("No") } },
)

fun useQuestion(pc: String, chosen: String?): String = if (chosen.isNullOrEmpty()) "Use $pc?" else "Use $pc instead of $chosen?"
