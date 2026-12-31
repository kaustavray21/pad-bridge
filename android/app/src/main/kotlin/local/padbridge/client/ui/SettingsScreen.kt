package local.padbridge.client.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp

/** Settings of the app itself. */
@Composable
fun SettingsScreen(ui: AppUi, actions: UiActions) {
    BackHandler { actions.goHome() }
    Page(maxWidth = 720.dp) {
        PageHeader("Settings", back = actions::goHome)
        Panel {
            SectionTitle("Theme")
            ThemeChooser(ui.theme, actions::selectTheme)
            Text(
                "System follows this device's dark mode. The PC's picture always has a black background.",
                style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}

@Composable
private fun ThemeChooser(theme: ThemeChoice, onChoose: (ThemeChoice) -> Unit) {
    SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
        for ((i, choice) in ThemeChoice.entries.withIndex()) {
            SegmentedButton(
                selected = choice == theme, onClick = { onChoose(choice) },
                shape = SegmentedButtonDefaults.itemShape(i, ThemeChoice.entries.size),
            ) { Text(choice.label) }
        }
    }
}
