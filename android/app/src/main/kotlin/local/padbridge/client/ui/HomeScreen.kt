package local.padbridge.client.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.LinkOff
import androidx.compose.material.icons.rounded.PlayArrow
import androidx.compose.material.icons.rounded.Settings
import androidx.compose.material.icons.rounded.Wifi
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp

/** Home: pick what PadBridge should do, set it up, and start it. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun HomeScreen(ui: AppUi, actions: UiActions) {
    Page {
        PageHeader("PadBridge") { StatusChip(ui.state) }
        FlowRow {
            TextButton(onClick = actions::openConnect) {
                Icon(Icons.Rounded.Wifi, null, Modifier.size(18.dp))
                Spacer(Modifier.width(6.dp))
                Text("Connect wirelessly")
            }
            TextButton(onClick = actions::disconnect) {
                Icon(Icons.Rounded.LinkOff, null, Modifier.size(18.dp))
                Spacer(Modifier.width(6.dp))
                Text("Disconnect")
            }
            TextButton(onClick = actions::openSettings) {
                Icon(Icons.Rounded.Settings, null, Modifier.size(18.dp))
                Spacer(Modifier.width(6.dp))
                Text("Settings")
            }
        }
        Modes(ui, actions)
        Panel {
            when (ui.mode) {
                Mode.EXTEND -> ExtendOptions(ui, actions)
                Mode.MIRROR -> MirrorOptions(ui, actions)
                Mode.SECOND_SCREEN -> SecondScreenOptions(ui, actions)
            }
            StartRow(hint = { Text(startHint(ui), it, color = MaterialTheme.colorScheme.onSurfaceVariant) }) { modifier ->
                Button(onClick = actions::start, modifier, enabled = canStart(ui), contentPadding = PaddingValues(horizontal = Space.xl, vertical = Space.l)) {
                    Icon(Icons.Rounded.PlayArrow, null)
                    Spacer(Modifier.width(8.dp))
                    Text(
                        when (ui.mode) {
                            Mode.EXTEND -> "Show the PC"
                            Mode.MIRROR -> "Start mirroring"
                            Mode.SECOND_SCREEN -> "Start second screen"
                        },
                        style = MaterialTheme.typography.titleMedium,
                    )
                }
            }
        }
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
        hint(Modifier)
        button(Modifier.fillMaxWidth())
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
    SoundChooser(ui.soundOutputs) { actions.chooseSound(it) }
}

@Composable
private fun MirrorOptions(ui: AppUi, actions: UiActions) {
    SectionTitle("Show this tablet on")
    when {
        ui.connected == null -> Text("Waiting for the PC…")
        !ui.can("video.mirror") -> Text("Update PadBridge on the PC to mirror.")
        ui.displays.isEmpty() -> Text("The PC has no display to show it on.")
        else -> DisplayChooser(ui.displays, ui.chosenDisplay?.id) { actions.selectDisplay(it) }
    }
    SectionTitle("Quality")
    QualityChooser(ui.quality) { actions.selectQuality(it) }
    if (ui.can("audio.tablet_capture")) {
        SectionTitle("Tablet sound plays on")
        TabletSoundChooser(ui.soundOutputs, ui.tabletAudio.output, ui.tabletAudio.state) { actions.chooseTabletSound(it) }
    }
    SecureAppsNote(ui.can("control.open_url")) { actions.openOnPc(it) }
}

@Composable
private fun SecondScreenOptions(ui: AppUi, actions: UiActions) {
    SectionTitle("Give this display its own Android desktop")
    when {
        ui.connected == null -> Text("Waiting for the PC…")
        !ui.can("display.second_screen") -> Text("Update PadBridge on the PC for the second screen.")
        ui.displays.isEmpty() -> Text("The PC has no display to show it on.")
        else -> DisplayChooser(ui.displays, ui.chosenDisplay?.id) { actions.selectDisplay(it) }
    }
    SectionTitle("Quality")
    QualityChooser(ui.quality) { actions.selectQuality(it) }
    SectionTitle("Size of apps and icons")
    TvSizeChooser(ui.tvSize) { actions.selectTvSize(it) }
    if (ui.can("audio.tablet_capture")) {
        SectionTitle("Tablet sound plays on")
        TabletSoundChooser(ui.soundOutputs, ui.tabletAudio.output, ui.tabletAudio.state) { actions.chooseTabletSound(it) }
    }
    Text(
        "Use the PC's mouse and keyboard on that display: move the pointer onto it, and click once before typing. " +
            "This tablet stays free for something else.",
        color = MaterialTheme.colorScheme.onSurfaceVariant,
    )
    SecureAppsNote(ui.can("control.open_url")) { actions.openOnPc(it) }
}

fun canStart(ui: AppUi): Boolean = ui.connected != null && when (ui.mode) {
    Mode.EXTEND -> true
    Mode.MIRROR -> ui.can("video.mirror") && ui.chosenDisplay != null
    Mode.SECOND_SCREEN -> ui.can("display.second_screen") && ui.chosenDisplay != null
}

private fun startHint(ui: AppUi): String = when {
    ui.connected == null -> "Connect to the PC with USB, or tap Connect wirelessly."
    ui.mode == Mode.MIRROR -> "Android will ask to share your screen: tap \"Start now\"."
    ui.mode == Mode.SECOND_SCREEN -> "The display shows a desktop with an app drawer; you can also open apps from here."
    else -> "Tip: the handle at the bottom left brings you back here."
}
