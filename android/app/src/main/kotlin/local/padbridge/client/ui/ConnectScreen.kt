package local.padbridge.client.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.rounded.Computer
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import local.padbridge.client.protocol.HostAddress
import local.padbridge.client.protocol.PairingState

/** Pair with a PC over the local network: choose it, then compare a code (PROTOCOL.md §5.5). */
@Composable
fun ConnectScreen(ui: AppUi, actions: UiActions) {
    BackHandler { actions.closeConnect() }
    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.surface) {
        Column(
            Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 24.dp, vertical = 20.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                IconButton(onClick = actions::closeConnect) { Icon(Icons.AutoMirrored.Rounded.ArrowBack, "Back") }
                Text("Connect wirelessly", style = MaterialTheme.typography.headlineSmall)
            }
            when (val pairing = ui.pairing) {
                null -> ChoosePc(ui, actions, problem = null)
                is PairingState.Failed -> ChoosePc(ui, actions, problem = pairing.reason)
                PairingState.Connecting -> Busy("Connecting…")
                is PairingState.Compare -> Compare(pairing, actions)
                is PairingState.WaitingForPc -> {
                    BigCode(pairing.code)
                    Busy("Now click \"Same code\" on ${pairing.hostName}.")
                }
                is PairingState.Paired -> {
                    Text("Paired with ${pairing.hostName}. It connects by itself from now on.")
                    Button(onClick = actions::closeConnect) { Text("Done") }
                }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ChoosePc(ui: AppUi, actions: UiActions, problem: String?) {
    problem?.let { Text(it, color = MaterialTheme.colorScheme.error) }
    Text("1. On the PC, open PadBridge and click Pair next to \"Pair a device\".\n2. Choose the PC here. Both must be on the same network.")
    for (pc in ui.foundPcs) {
        Card(onClick = { actions.pairWith(pc.address) }, Modifier.fillMaxWidth().widthIn(max = 560.dp)) {
            Row(Modifier.padding(18.dp), horizontalArrangement = Arrangement.spacedBy(14.dp), verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Rounded.Computer, null)
                Column {
                    Text(pc.name, style = MaterialTheme.typography.titleMedium)
                    Text(pc.address.toString(), color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }
    }
    if (ui.foundPcs.isEmpty()) Busy("Looking for PCs…")
    var typed by rememberSaveable { mutableStateOf("") }
    val address = HostAddress.parse(typed)
    SectionTitle("Not listed? Type the address the PC shows")
    FlowRow(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        OutlinedTextField(
            typed, { typed = it }, placeholder = { Text("192.168.1.4") }, singleLine = true,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Go),
            keyboardActions = KeyboardActions(onGo = { address?.let(actions::pairWith) }),
        )
        Button(onClick = { address?.let(actions::pairWith) }, enabled = address != null, modifier = Modifier.align(Alignment.CenterVertically)) {
            Text("Connect")
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Compare(pairing: PairingState.Compare, actions: UiActions) {
    BigCode(pairing.code)
    Text("Does ${pairing.hostName} show the same code? If not, someone may be in between: choose Different.")
    FlowRow(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        OutlinedButton(onClick = { actions.answerCode(false) }) { Text("Different") }
        Button(onClick = { actions.answerCode(true) }) { Text("Same code") }
    }
}

@Composable
private fun BigCode(code: String) =
    Text("${code.take(3)} ${code.drop(3)}", style = MaterialTheme.typography.displayLarge, color = MaterialTheme.colorScheme.primary)

@Composable
private fun Busy(text: String) {
    Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
        CircularProgressIndicator(Modifier.size(22.dp), strokeWidth = 3.dp)
        Text(text)
    }
}
