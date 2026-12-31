package local.padbridge.client.ui

import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.size
import androidx.compose.material.icons.rounded.Stop
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp

/** While mirroring: what is shown where, with Stop, Switch display, and sound. */
@Composable
fun MirrorScreen(ui: AppUi, actions: UiActions) {
    val run = ui.mirror ?: return
    val colors = MaterialTheme.colorScheme
    Page(maxWidth = 820.dp) {
        PageHeader("Mirroring") { if (!LocalNarrow.current) ConnectionButton(ui.state, actions::openDevices) }
        RunningPanel(Mode.MIRROR, run.displayName, mirrorStatus(run), "Stop mirroring", actions::stopMirror, actions::backToApps)
        Text(
            "${run.quality.label} · ${run.framesSent} frames sent",
            style = MaterialTheme.typography.bodyMedium, color = colors.onSurfaceVariant,
        )
        if (ui.displays.size > 1) {
            SectionTitle("Show on another display")
            DisplayChooser(ui.displays, run.display) { if (it != run.display) actions.switchMirror(it) }
        }
        if (ui.can("audio.tablet_capture")) {
            DeviceSoundTitle()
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
