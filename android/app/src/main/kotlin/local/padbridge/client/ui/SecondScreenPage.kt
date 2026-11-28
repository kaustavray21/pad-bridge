package local.padbridge.client.ui

import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.automirrored.rounded.ArrowForward
import androidx.compose.material.icons.rounded.Apps
import androidx.compose.material.icons.rounded.History
import androidx.compose.material.icons.rounded.Home
import androidx.compose.material3.OutlinedButton
import androidx.compose.material.icons.rounded.Mouse
import androidx.compose.material.icons.rounded.Stop
import androidx.compose.material.icons.rounded.Widgets
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp

/** While the second screen runs: its state, Stop, apps to open there, and sound. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun SecondScreenPage(ui: AppUi, actions: UiActions) {
    val colors = MaterialTheme.colorScheme
    val status = ui.secondScreen
    val displayName = ui.displays.firstOrNull { it.id == status?.display }?.name ?: ui.chosenDisplay?.name ?: "the PC display"
    Surface(Modifier.fillMaxSize(), color = colors.surface) {
        Box(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(32.dp), contentAlignment = Alignment.TopCenter) {
            Column(Modifier.widthIn(max = 900.dp), verticalArrangement = Arrangement.spacedBy(16.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Box(Modifier.size(64.dp).clip(CircleShape).background(colors.primaryContainer), contentAlignment = Alignment.Center) {
                        Icon(Icons.Rounded.Widgets, null, Modifier.size(32.dp), tint = colors.onPrimaryContainer)
                    }
                    Spacer(Modifier.width(18.dp))
                    Column(Modifier.weight(1f)) {
                        Text("Second screen on $displayName", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.SemiBold)
                        Text(
                            when (status?.state) {
                                "showing" -> "On screen now: a separate Android desktop."
                                "failed", "stopped" -> status.detail.ifEmpty { status.state }
                                else -> "Starting the second screen…"
                            },
                            color = colors.onSurfaceVariant,
                        )
                    }
                    StatusChip(ui.state)
                }
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    FilledTonalButton(onClick = actions::backToApps) {
                        Icon(Icons.Rounded.Apps, null)
                        Spacer(Modifier.width(8.dp))
                        Text("Back to my apps")
                    }
                    Button(
                        onClick = actions::stopSecondScreen,
                        colors = ButtonDefaults.buttonColors(containerColor = colors.error, contentColor = colors.onError),
                    ) {
                        Icon(Icons.Rounded.Stop, null)
                        Spacer(Modifier.width(8.dp))
                        Text("Stop second screen")
                    }
                }
                SectionTitle("Control $displayName")
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    for ((key, icon, label) in listOf(
                        Triple("back", Icons.AutoMirrored.Rounded.ArrowBack, "Back"),
                        Triple("home", Icons.Rounded.Home, "Home"),
                        Triple("recents", Icons.Rounded.History, "Recent apps"),
                        Triple("forward", Icons.AutoMirrored.Rounded.ArrowForward, "Forward"),
                    )) {
                        OutlinedButton(onClick = { actions.secondScreenKey(key) }) {
                            Icon(icon, null, Modifier.size(18.dp))
                            Spacer(Modifier.width(8.dp))
                            Text(label)
                        }
                    }
                }
                Text(
                    "On the PC: move the pointer to the bottom of $displayName for the same bar, or use Alt+← / Alt+→, Alt+Home, Alt+R.",
                    style = MaterialTheme.typography.bodySmall, color = colors.onSurfaceVariant,
                )
                val recent = ui.tvRecents.mapNotNull { p -> ui.apps.firstOrNull { it.packageName == p } }
                if (recent.isNotEmpty()) {
                    SectionTitle("Recent on $displayName")
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        for (app in recent) AppTile(app) { actions.openOnTv(app.packageName) }
                    }
                }
                if (ui.displays.size > 1 && status?.display != null) {
                    SectionTitle("Show on another display")
                    DisplayChooser(ui.displays, status.display) { if (it != status.display) actions.switchSecondScreen(it) }
                    Text(
                        "Switching restarts the second screen; apps open on it close.",
                        style = MaterialTheme.typography.bodySmall, color = colors.onSurfaceVariant,
                    )
                }
                Card(colors = CardDefaults.cardColors(containerColor = colors.surfaceContainerHigh), shape = MaterialTheme.shapes.large) {
                    Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                        Icon(Icons.Rounded.Mouse, null, tint = colors.primary)
                        Spacer(Modifier.width(12.dp))
                        Text(
                            "Use the PC's mouse and keyboard: move the pointer onto $displayName, click once, then type. " +
                                "Right-click opens menus; the mouse's back button goes back.",
                            style = MaterialTheme.typography.bodyMedium,
                        )
                    }
                }
                SectionTitle("Open an app on $displayName")
                if (ui.apps.isEmpty()) {
                    Text("Loading your apps…", color = colors.onSurfaceVariant)
                } else {
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        for (app in ui.apps) AppTile(app) { actions.openOnTv(app.packageName) }
                    }
                }
                if (ui.can("audio.tablet_capture")) {
                    SectionTitle("Tablet sound plays on")
                    TabletSoundChooser(ui.soundOutputs, ui.tabletAudio.output, ui.tabletAudio.state) { actions.chooseTabletSound(it) }
                }
                SecureAppsNote(ui.can("control.open_url")) { actions.openOnPc(it) }
            }
        }
    }
}

@Composable
private fun AppTile(app: LaunchableApp, onClick: () -> Unit) {
    Card(
        onClick = onClick,
        modifier = Modifier.width(104.dp),
        shape = MaterialTheme.shapes.large,
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainer),
    ) {
        Column(Modifier.padding(10.dp).width(84.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            app.icon?.let { Image(it, null, Modifier.size(48.dp)) } ?: Box(Modifier.size(48.dp))
            Spacer(Modifier.height(6.dp))
            Text(
                app.label, style = MaterialTheme.typography.labelMedium, maxLines = 2,
                overflow = TextOverflow.Ellipsis, textAlign = TextAlign.Center,
            )
        }
    }
}
