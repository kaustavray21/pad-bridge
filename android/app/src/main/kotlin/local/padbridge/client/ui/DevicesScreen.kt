package local.padbridge.client.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.MoreVert
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import local.padbridge.client.SearchState
import local.padbridge.client.protocol.HostAddress
import local.padbridge.client.protocol.PairingState
import local.padbridge.client.ui.icons.Computer
import local.padbridge.client.ui.icons.WifiOff

/** Paired PCs, those found on this network, and what to do with them. */
@Composable
fun DevicesScreen(ui: AppUi, actions: UiActions) {
    BackHandler { actions.goHome() }
    var forgetting by remember { mutableStateOf<PcEntry?>(null) }
    var opened by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { opened = true } // what is listed from the start does not move in
    Page(maxWidth = 820.dp) {
        PageHeader("Devices")
        val (new, paired) = ui.pcs.partition { it.state == PcState.NEW }
        SectionTitle("Your PCs")
        Panel {
            for (pc in paired) key(pc.keyId) { Arriving(opened) { PcRow(pc, actions) { forgetting = pc } } }
            if (paired.isEmpty()) Hint("No PC yet", "Pair one below, or plug in a USB cable and click Pair over USB on the PC.")
        }
        Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
            SectionTitle("Nearby")
            when {
                !ui.wifi -> Unit
                ui.search == SearchState.SEARCHING -> Searching()
                else -> FilledTonalButton(onClick = actions::searchPcs) { Text(if (ui.search == SearchState.IDLE) "Search" else "Search again") }
            }
        }
        Panel {
            for (pc in new) key(pc.address) { Arriving(opened) { PcRow(pc, actions) {} } }
            if (new.isEmpty()) searchHint(ui.wifi, ui.search).let { (title, advice) -> Hint(title, advice, offline = !ui.wifi) }
        }
        SectionTitle("Not listed?")
        Panel { TypedAddress(actions) }
    }
    ui.pairing?.let { PairingDialog(it, actions) }
    forgetting?.let { pc ->
        AlertDialog(
            onDismissRequest = { forgetting = null },
            title = { Text("Forget ${pc.name}?") },
            text = { Text("This device can no longer connect to it until you pair them again.") },
            confirmButton = { Button(onClick = { forgetting = null; pc.keyId?.let(actions::forgetPc) }) { Text("Forget") } },
            dismissButton = { TextButton(onClick = { forgetting = null }) { Text("Cancel") } },
        )
    }
}

@Composable
private fun Searching() = Row(Modifier.heightIn(min = 48.dp), horizontalArrangement = Arrangement.spacedBy(Space.s), verticalAlignment = Alignment.CenterVertically) {
    CircularProgressIndicator(Modifier.size(16.dp), strokeWidth = 2.dp)
    Text("Searching", style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
}

@Composable
private fun PcRow(pc: PcEntry, actions: UiActions, onForget: () -> Unit) {
    val colors = MaterialTheme.colorScheme
    // Beside a button and a menu, a phone has no room left for the text.
    val buttonBelow = LocalNarrow.current && pc.keyId != null
    Column {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(Space.m), verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.Rounded.Computer, null, tint = blended(if (pc.state == PcState.CONNECTED) colors.primary else colors.onSurfaceVariant))
            Column(Modifier.weight(1f)) {
                Text(pc.name, style = MaterialTheme.typography.titleMedium)
                Text(
                    pc.detail, style = MaterialTheme.typography.bodyMedium,
                    color = if (pc.state == PcState.REJECTED) colors.error else colors.onSurfaceVariant,
                )
            }
            if (!buttonBelow) PcButton(pc, actions)
            if (pc.keyId != null) PcMenu(pc, onForget)
        }
        if (buttonBelow) Box(Modifier.padding(start = 24.dp + Space.m)) { PcButton(pc, actions) }
    }
}

@Composable
private fun PcButton(pc: PcEntry, actions: UiActions) {
    val pair = { pc.address?.let(actions::pairWith) ?: Unit }
    when (pc.state) {
        PcState.CONNECTED -> OutlinedButton(onClick = actions::disconnect) { Text("Disconnect") }
        PcState.CONNECTING -> OutlinedButton(onClick = actions::disconnect) { Text("Cancel") }
        PcState.AVAILABLE -> Button(onClick = { pc.keyId?.let(actions::connectTo) }) { Text("Connect") }
        // It may still answer over a cable, or where the network hides announcements.
        PcState.OFFLINE -> FilledTonalButton(onClick = { pc.keyId?.let(actions::connectTo) }) { Text("Connect") }
        PcState.REJECTED -> Button(onClick = pair, enabled = pc.address != null) { Text("Pair") }
        PcState.NEW -> Button(onClick = pair) { Text("Pair") }
    }
}

@Composable
private fun PcMenu(pc: PcEntry, onForget: () -> Unit) {
    var open by remember { mutableStateOf(false) }
    Box {
        IconButton(onClick = { open = true }) { Icon(Icons.Rounded.MoreVert, "Options for ${pc.name}") }
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            DropdownMenuItem(text = { Text("Forget") }, onClick = { open = false; onForget() })
        }
    }
}

@Composable
private fun Hint(title: String, advice: String, offline: Boolean = false) {
    Row(horizontalArrangement = Arrangement.spacedBy(Space.m)) {
        if (offline) Icon(Icons.Rounded.WifiOff, null, tint = MaterialTheme.colorScheme.onSurfaceVariant)
        Column {
            Text(title, style = MaterialTheme.typography.titleMedium)
            Text(advice, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
private fun TypedAddress(actions: UiActions) {
    var typed by rememberSaveable { mutableStateOf("") }
    val address = HostAddress.parse(typed)
    val go = { address?.let(actions::pairWith) ?: Unit }
    Text("Type the address that the PC shows in Konkatter, under Settings > Wireless.", color = MaterialTheme.colorScheme.onSurfaceVariant)
    Row(horizontalArrangement = Arrangement.spacedBy(Space.m), verticalAlignment = Alignment.CenterVertically) {
        OutlinedTextField(
            typed, { typed = it }, Modifier.weight(1f), label = { Text("Address") }, placeholder = { Text("192.168.1.4") }, singleLine = true,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Go),
            keyboardActions = KeyboardActions(onGo = { go() }),
        )
        Button(onClick = go, enabled = address != null) { Text("Pair") }
    }
}

/** Pairing step by step: comparing the code is what makes it safe (PROTOCOL.md §5.5). */
@Composable
private fun PairingDialog(pairing: PairingState, actions: UiActions) {
    val finished = pairing is PairingState.Paired || pairing is PairingState.Failed
    AlertDialog(
        onDismissRequest = { if (finished) actions.closePairing() }, // a stray tap must not cancel it
        title = {
            Text(
                when (pairing) {
                    PairingState.Connecting -> "Connecting…"
                    is PairingState.Compare -> "Same code on ${pairing.hostName}?"
                    is PairingState.WaitingForPc -> "Now confirm on ${pairing.hostName}"
                    is PairingState.Paired -> "Paired with ${pairing.hostName}"
                    is PairingState.Failed -> "That did not work"
                },
            )
        },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(Space.m)) {
                when (pairing) {
                    PairingState.Connecting -> CircularProgressIndicator()
                    is PairingState.Compare -> {
                        BigCode(pairing.code)
                        Text("If the codes differ, someone may be in between: choose Different.")
                    }
                    is PairingState.WaitingForPc -> {
                        BigCode(pairing.code)
                        Text("Click \"Same code\" there.")
                    }
                    is PairingState.Paired -> Text("It connects by itself from now on.")
                    is PairingState.Failed -> {
                        Text(pairing.reason)
                        Text("The PC must be waiting: open Konkatter there, then Devices, and click Pair.")
                    }
                }
            }
        },
        confirmButton = {
            when (pairing) {
                is PairingState.Compare -> Button(onClick = { actions.answerCode(true) }) { Text("Same code") }
                is PairingState.Paired -> Button(onClick = actions::closePairing) { Text("Done") }
                is PairingState.Failed -> Button(onClick = actions::closePairing) { Text("Close") }
                else -> TextButton(onClick = actions::closePairing) { Text("Cancel") }
            }
        },
        dismissButton = {
            if (pairing is PairingState.Compare) OutlinedButton(onClick = { actions.answerCode(false) }) { Text("Different") }
        },
    )
}

@Composable
private fun BigCode(code: String) =
    Text("${code.take(3)} ${code.drop(3)}", style = MaterialTheme.typography.displayMedium, color = MaterialTheme.colorScheme.primary)
