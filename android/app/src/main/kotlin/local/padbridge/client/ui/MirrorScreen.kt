package local.padbridge.client.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Apps
import androidx.compose.material.icons.rounded.Cast
import androidx.compose.material.icons.rounded.Stop
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp

/** While mirroring: what is shown where, with Stop, Switch display, and sound. */
@Composable
fun MirrorScreen(ui: AppUi, actions: UiActions) {
    val run = ui.mirror ?: return
    val colors = MaterialTheme.colorScheme
    Page(maxWidth = 820.dp) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            PanelButton()
            Box(Modifier.size(64.dp).clip(CircleShape).background(colors.primaryContainer), contentAlignment = Alignment.Center) {
                Icon(Icons.Rounded.Cast, null, Modifier.size(32.dp), tint = colors.onPrimaryContainer)
            }
            Spacer(Modifier.width(18.dp))
            Column(Modifier.weight(1f)) {
                Text("Mirroring to ${run.displayName}", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.SemiBold)
                Text(mirrorStatus(run), color = colors.onSurfaceVariant)
            }
            if (!LocalNarrow.current) StatusChip(ui.state)
        }
        Text(
            "${run.quality.label} · ${run.framesSent} frames sent",
            style = MaterialTheme.typography.bodyMedium, color = colors.onSurfaceVariant,
        )
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            FilledTonalButton(onClick = actions::backToApps) {
                Icon(Icons.Rounded.Apps, null)
                Spacer(Modifier.width(8.dp))
                Text("Back to my apps")
            }
            Button(
                onClick = actions::stopMirror,
                colors = ButtonDefaults.buttonColors(containerColor = colors.error, contentColor = colors.onError),
            ) {
                Icon(Icons.Rounded.Stop, null)
                Spacer(Modifier.width(8.dp))
                Text("Stop mirroring")
            }
        }
        if (ui.displays.size > 1) {
            SectionTitle("Show on another display")
            DisplayChooser(ui.displays, run.display) { if (it != run.display) actions.switchMirror(it) }
        }
        if (ui.can("audio.tablet_capture")) {
            SectionTitle("Tablet sound plays on")
            TabletSoundChooser(ui.soundOutputs, ui.tabletAudio.output, ui.tabletAudio.state) { actions.chooseTabletSound(it) }
        }
        Spacer(Modifier.height(4.dp))
        SecureAppsNote(ui.can("control.open_url")) { actions.openOnPc(it) }
    }
}

private fun mirrorStatus(run: MirrorRun): String = when (run.status?.state) {
    null, "starting" -> "Starting the window on the PC…"
    "showing" -> "On screen now. Leave PadBridge to use your apps; they appear there."
    else -> run.status.detail.ifEmpty { run.status.state }
}
