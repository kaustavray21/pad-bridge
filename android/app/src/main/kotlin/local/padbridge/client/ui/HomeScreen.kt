package local.padbridge.client.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.LinkOff
import androidx.compose.material.icons.rounded.PlayArrow
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import local.padbridge.client.R

/** Home: pick what PadBridge should do, set it up, and start it. */
@Composable
fun HomeScreen(ui: AppUi, actions: UiActions) {
    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.surface) {
        Column(
            Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 40.dp, vertical = 28.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(
                    painterResource(R.drawable.ic_launcher_foreground), null,
                    Modifier.size(56.dp), tint = MaterialTheme.colorScheme.primary,
                )
                Text("PadBridge", style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.SemiBold)
                Spacer(Modifier.width(20.dp))
                StatusChip(ui.state)
                Spacer(Modifier.weight(1f))
                TextButton(onClick = actions::disconnect) {
                    Icon(Icons.Rounded.LinkOff, null, Modifier.size(18.dp))
                    Spacer(Modifier.width(6.dp))
                    Text("Disconnect")
                }
            }
            Spacer(Modifier.height(24.dp))
            Text("What would you like to do?", style = MaterialTheme.typography.headlineSmall)
            Spacer(Modifier.height(16.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(16.dp)) {
                for (mode in Mode.entries) {
                    val available = when (mode) {
                        Mode.EXTEND -> true
                        Mode.MIRROR -> true
                        Mode.SECOND_SCREEN -> ui.can("display.second_screen")
                    }
                    ModeCard(
                        mode, selected = ui.mode == mode, enabled = available,
                        badge = if (!available) "Coming next" else null,
                        onClick = { actions.selectMode(mode) }, modifier = Modifier.weight(1f),
                    )
                }
            }
            Spacer(Modifier.height(20.dp))
            Card(
                Modifier.fillMaxWidth(), shape = MaterialTheme.shapes.extraLarge,
                colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainer),
            ) {
                Column(Modifier.padding(24.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
                    when (ui.mode) {
                        Mode.EXTEND -> ExtendOptions(ui, actions)
                        Mode.MIRROR -> MirrorOptions(ui, actions)
                        Mode.SECOND_SCREEN -> Text("Second screen is being built.")
                    }
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(startHint(ui), Modifier.weight(1f), color = MaterialTheme.colorScheme.onSurfaceVariant)
                        Button(onClick = actions::start, enabled = canStart(ui), contentPadding = androidx.compose.foundation.layout.PaddingValues(horizontal = 28.dp, vertical = 14.dp)) {
                            Icon(Icons.Rounded.PlayArrow, null)
                            Spacer(Modifier.width(8.dp))
                            Text(if (ui.mode == Mode.EXTEND) "Show the PC" else "Start mirroring", style = MaterialTheme.typography.titleMedium)
                        }
                    }
                }
            }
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
    SectionTitle("PC sound plays on")
    SoundChooser(ui.soundOutputs) { actions.chooseSound(it) }
    SecureAppsNote(ui.can("control.open_url")) { actions.openOnPc(it) }
}

fun canStart(ui: AppUi): Boolean = ui.connected != null && when (ui.mode) {
    Mode.EXTEND -> true
    Mode.MIRROR -> ui.can("video.mirror") && ui.chosenDisplay != null
    Mode.SECOND_SCREEN -> false
}

private fun startHint(ui: AppUi): String = when {
    ui.connected == null -> "Connect the tablet to the PC with USB."
    ui.mode == Mode.MIRROR -> "Android will ask to share your screen: tap \"Start now\"."
    else -> "Tip: the handle at the bottom left brings you back here."
}
