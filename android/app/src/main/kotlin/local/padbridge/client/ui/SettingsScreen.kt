package local.padbridge.client.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import local.padbridge.client.BuildConfig
import local.padbridge.client.protocol.ClientDevice
import local.padbridge.client.protocol.ProtocolVersion

/** Settings of the app itself. */
@Composable
fun SettingsScreen(ui: AppUi, actions: UiActions) {
    BackHandler { actions.goHome() }
    Page(maxWidth = 720.dp) {
        PageHeader("Settings")
        Panel {
            SectionTitle("Theme")
            ThemeChooser(ui.theme, actions::selectTheme)
            Text(
                "System follows this device's dark mode. The PC's picture always has a black background.",
                style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        Panel {
            SectionTitle("Small keyboard")
            KeyboardSwitch(ui.keyboard, actions)
            Text(
                "While extending the PC, a small keyboard appears next to a text box that you tap. The PC's own keyboard keeps working.",
                style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        Panel {
            SectionTitle("Name of this device")
            DeviceName(ui.deviceName, actions::renameDevice)
        }
        Text(
            "Konkatter ${BuildConfig.VERSION_NAME} · protocol ${ProtocolVersion.STRING}",
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

@Composable
private fun DeviceName(name: String, onSave: (String) -> Unit) {
    var typed by rememberSaveable(name) { mutableStateOf(name) }
    val focus = LocalFocusManager.current
    val save = { focus.clearFocus(); onSave(typed) }
    Row(horizontalArrangement = Arrangement.spacedBy(Space.m), verticalAlignment = Alignment.CenterVertically) {
        OutlinedTextField(
            typed, { typed = it.take(ClientDevice.MAX_NAME) }, Modifier.weight(1f), label = { Text("Name") }, singleLine = true,
            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done), keyboardActions = KeyboardActions(onDone = { save() }),
        )
        Button(onClick = save, enabled = typed.trim() != name) { Text("Save") }
    }
    Text(
        "PCs list this device under this name. Leave it empty to use the name from Android's settings.",
        style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
    )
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
