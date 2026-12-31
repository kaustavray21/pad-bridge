package local.padbridge.client.ui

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
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.VolumeOff
import androidx.compose.material.icons.automirrored.rounded.VolumeUp
import androidx.compose.material.icons.rounded.Home
import androidx.compose.material.icons.rounded.LinkOff
import androidx.compose.material.icons.rounded.Tune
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
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp

/**
 * Over the PC picture: one small handle in the bottom-left corner (the least used part of
 * a desktop). It opens a sheet with sound, volume, and the way back Home. Everything else
 * on screen goes to the PC.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ExtendControls(ui: AppUi, actions: UiActions) {
    var open by rememberSaveable { mutableStateOf(false) }
    Box(Modifier.fillMaxSize()) {
        FilledTonalIconButton(
            onClick = { open = true },
            modifier = Modifier.align(Alignment.BottomStart).padding(12.dp).size(44.dp).alpha(0.7f),
            colors = IconButtonDefaults.filledTonalIconButtonColors(),
        ) { Icon(Icons.Rounded.Tune, "PadBridge controls") }
    }
    if (!open) return
    ModalBottomSheet(onDismissRequest = { open = false }, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.fillMaxWidth().padding(horizontal = 32.dp).padding(bottom = 32.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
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
                OutlinedButton(onClick = { open = false; actions.disconnect() }) {
                    Icon(Icons.Rounded.LinkOff, null, Modifier.size(18.dp))
                    Spacer(Modifier.width(8.dp))
                    Text("Disconnect")
                }
            }
        }
    }
}

/** The whole app UI for the current page. */
@Composable
fun PadBridgeApp(ui: AppUi, actions: UiActions) {
    PadBridgeTheme {
        when (ui.screen) {
            Screen.HOME -> HomeScreen(ui, actions)
            Screen.EXTEND -> ExtendControls(ui, actions)
            Screen.MIRRORING -> if (ui.mirror != null) MirrorScreen(ui, actions) else HomeScreen(ui, actions)
            Screen.SECOND_SCREEN -> SecondScreenPage(ui, actions)
        }
    }
}
