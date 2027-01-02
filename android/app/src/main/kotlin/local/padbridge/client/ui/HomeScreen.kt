package local.padbridge.client.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.width
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.PlayArrow
import androidx.compose.material.icons.rounded.Settings
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import local.padbridge.client.protocol.ConnectionState
import local.padbridge.client.ui.icons.Devices

/** Home: pick what PadBridge should do, set it up, and start it. */
@Composable
fun HomeScreen(ui: AppUi, actions: UiActions) {
    val action = homeAction(ui)
    Page(action = {
        StartRow(hint = { Text(action.hint, it, color = MaterialTheme.colorScheme.onSurfaceVariant) }) { modifier ->
            Button(
                onClick = when (action.leadsTo) {
                    LeadsTo.MODE -> actions::start
                    LeadsTo.DEVICES -> actions::openDevices
                    LeadsTo.WIRELESS_DEBUGGING -> actions::openWirelessDebugging
                }, modifier, enabled = action.enabled,
                contentPadding = PaddingValues(horizontal = Space.xl, vertical = Space.l),
            ) {
                Icon(
                    when (action.leadsTo) {
                        LeadsTo.MODE -> Icons.Rounded.PlayArrow
                        LeadsTo.DEVICES -> Icons.Rounded.Devices
                        LeadsTo.WIRELESS_DEBUGGING -> Icons.Rounded.Settings
                    },
                    null,
                )
                Spacer(Modifier.width(8.dp))
                Text(action.label, style = MaterialTheme.typography.titleMedium)
            }
        }
    }) {
        PageHeader(if (LocalNarrow.current) "Home" else "What would you like to do?") { ConnectionButton(ui, actions::openDevices) }
        Modes(ui, actions)
        Panel {
            Transition(ui.mode, ui, rise = false) { mode, shown ->
                Column(verticalArrangement = Arrangement.spacedBy(Space.m)) {
                    when (mode) {
                        Mode.EXTEND -> ExtendOptions(shown, actions)
                        Mode.MIRROR -> MirrorOptions(shown, actions)
                        Mode.SECOND_SCREEN -> SecondScreenOptions(shown, actions)
                    }
                }
            }
        }
        if (ui.can("video.camera")) Panel { CameraChooser(ui, actions) }
    }
}

/** What PadBridge can do: side by side, or below each other on a phone. */
@Composable
private fun Modes(ui: AppUi, actions: UiActions) {
    @Composable
    fun card(mode: Mode, modifier: Modifier) {
        val available = mode != Mode.SECOND_SCREEN || ui.connected == null || ui.can("display.second_screen")
        ModeCard(
            mode, selected = ui.mode == mode, enabled = available, badge = if (!available) "Update the PC" else null,
            onClick = { actions.selectMode(mode) }, modifier = modifier,
        )
    }
    if (LocalNarrow.current) {
        Column(verticalArrangement = Arrangement.spacedBy(Space.s)) {
            for (mode in Mode.entries) card(mode, Modifier.fillMaxWidth())
        }
    } else {
        Row(Modifier.height(IntrinsicSize.Max), horizontalArrangement = Arrangement.spacedBy(Space.l)) {
            for (mode in Mode.entries) card(mode, Modifier.weight(1f).fillMaxHeight())
        }
    }
}

/** The hint next to the button, or above a full-width one on a phone. */
@Composable
private fun StartRow(hint: @Composable (Modifier) -> Unit, button: @Composable (Modifier) -> Unit) {
    if (LocalNarrow.current) {
        Column(verticalArrangement = Arrangement.spacedBy(Space.s)) {
            hint(Modifier)
            button(Modifier.fillMaxWidth())
        }
    } else {
        Row(horizontalArrangement = Arrangement.spacedBy(Space.l), verticalAlignment = Alignment.CenterVertically) {
            hint(Modifier.weight(1f))
            button(Modifier)
        }
    }
}

@Composable
private fun ExtendOptions(ui: AppUi, actions: UiActions) {
    SectionTitle("PC sound plays on")
    if (ui.connected == null) {
        Text("Connect to a PC to choose.", color = MaterialTheme.colorScheme.onSurfaceVariant)
    } else {
        SoundChooser(ui.soundOutputs) { actions.chooseSound(it) }
    }
}

@Composable
private fun MirrorOptions(ui: AppUi, actions: UiActions) {
    SectionTitle("Show this ${LocalDevice.current} on")
    when {
        ui.connected == null -> Text("Connect to a PC to see its displays.", color = MaterialTheme.colorScheme.onSurfaceVariant)
        !ui.can("video.mirror") -> Text("Update PadBridge on the PC to mirror.")
        ui.displays.isEmpty() -> Text("The PC has no display to show it on.")
        else -> DisplayChooser(ui.displays, ui.chosenDisplay?.id) { actions.selectDisplay(it) }
    }
    SectionTitle("Quality")
    QualityChooser(ui.quality) { actions.selectQuality(it) }
    if (ui.can("audio.tablet_capture")) {
        DeviceSoundTitle()
        TabletSoundChooser(ui.soundOutputs, ui.tabletAudio.output, ui.tabletAudio.state) { actions.chooseTabletSound(it) }
    }
    SecureAppsNote(ui.can("control.open_url")) { actions.openOnPc(it) }
}

@Composable
private fun SecondScreenOptions(ui: AppUi, actions: UiActions) {
    SectionTitle("Give this display its own Android desktop")
    when {
        ui.connected == null -> Text("Connect to a PC to see its displays.", color = MaterialTheme.colorScheme.onSurfaceVariant)
        !ui.can("display.second_screen") -> Text("Update PadBridge on the PC for the second screen.")
        ui.displays.isEmpty() -> Text("The PC has no display to show it on.")
        else -> DisplayChooser(ui.displays, ui.chosenDisplay?.id) { actions.selectDisplay(it) }
    }
    SectionTitle("Quality")
    QualityChooser(ui.quality) { actions.selectQuality(it) }
    SectionTitle("Size of apps and icons")
    TvSizeChooser(ui.tvSize) { actions.selectTvSize(it) }
    if (ui.can("audio.tablet_capture")) {
        DeviceSoundTitle()
        TabletSoundChooser(ui.soundOutputs, ui.tabletAudio.output, ui.tabletAudio.state) { actions.chooseTabletSound(it) }
    }
    Text(
        "Use the PC's mouse and keyboard on that display: move the pointer onto it, and click once before typing. " +
            "This ${LocalDevice.current} stays free for something else.",
        color = MaterialTheme.colorScheme.onSurfaceVariant,
    )
    SecureAppsNote(ui.can("control.open_url")) { actions.openOnPc(it) }
}

fun canStart(ui: AppUi): Boolean = ui.connected != null && when (ui.mode) {
    Mode.EXTEND -> true
    Mode.MIRROR -> ui.can("video.mirror") && ui.chosenDisplay != null
    Mode.SECOND_SCREEN -> ui.can("display.second_screen") && ui.chosenDisplay != null
}

const val CHOOSE_ANOTHER = "Choose another PC"

/** The button that Home leads to. Without a PC it opens Devices instead of being dead. */
data class HomeAction(val label: String, val hint: String, val enabled: Boolean = true, val leadsTo: LeadsTo = LeadsTo.MODE)

enum class LeadsTo { MODE, DEVICES, WIRELESS_DEBUGGING }

fun homeAction(ui: AppUi): HomeAction {
    if (ui.connected == null) {
        if (ui.waitingFor != null && ui.state !is ConnectionState.AuthFailed) {
            return HomeAction(CHOOSE_ANOTHER, "Waiting for ${ui.waitingFor}. It connects as soon as PadBridge runs there.", leadsTo = LeadsTo.DEVICES)
        }
        val hint = when (ui.state) {
            ConnectionState.NotPaired -> "Pair a PC first, over Wi-Fi or a USB cable."
            is ConnectionState.AuthFailed -> "The PC does not accept this device any more. Pair again."
            else -> "Connect a USB cable, or choose a PC."
        }
        return HomeAction("Choose a PC", hint, leadsTo = LeadsTo.DEVICES)
    }
    return when (ui.mode) {
        Mode.EXTEND -> HomeAction("Show the PC", "To come back, tap the small line at the bottom left.")
        Mode.MIRROR -> HomeAction("Start mirroring", "Android will ask to share your screen: tap \"Start now\".", canStart(ui))
        // Over the cable the PC has adb already; over Wi-Fi only Android can allow it.
        Mode.SECOND_SCREEN -> if (ui.connected?.address != null && ui.wirelessDebuggingOff) HomeAction(
            "Open Android's setting",
            "Over Wi-Fi this needs Wireless debugging: switch it on, then come back. Use it only on networks you trust.",
            leadsTo = LeadsTo.WIRELESS_DEBUGGING,
        ) else HomeAction("Start second screen", "The display shows a desktop with an app drawer.", canStart(ui))
    }
}
