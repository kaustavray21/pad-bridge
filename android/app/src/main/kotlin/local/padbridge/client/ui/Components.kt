package local.padbridge.client.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.KeyboardArrowRight
import androidx.compose.material.icons.automirrored.rounded.OpenInNew
import androidx.compose.material.icons.rounded.Apps
import androidx.compose.material.icons.rounded.Bluetooth
import androidx.compose.material.icons.rounded.Cast
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material.icons.rounded.DesktopWindows
import androidx.compose.material.icons.rounded.Laptop
import androidx.compose.material.icons.rounded.Lock
import androidx.compose.material.icons.rounded.Speaker
import androidx.compose.material.icons.rounded.Stop
import androidx.compose.material.icons.rounded.TabletAndroid
import androidx.compose.material.icons.rounded.Tv
import androidx.compose.material.icons.rounded.Widgets
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import local.padbridge.client.mirror.MirrorQuality
import local.padbridge.client.protocol.ConnectionState
import local.padbridge.client.protocol.DisplayInfo
import local.padbridge.client.protocol.SoundOutput

val Mode.icon: ImageVector
    get() = when (this) {
        Mode.EXTEND -> Icons.Rounded.DesktopWindows
        Mode.MIRROR -> Icons.Rounded.Cast
        Mode.SECOND_SCREEN -> Icons.Rounded.Widgets
    }

val Mode.title: String
    get() = when (this) {
        Mode.EXTEND -> "Extend the PC"
        Mode.MIRROR -> "Mirror to a display"
        Mode.SECOND_SCREEN -> "Second screen"
    }

fun Mode.blurb(device: String): String =
    when (this) {
        Mode.EXTEND -> "This $device becomes another screen of your PC. Touch it to use PC apps."
        Mode.MIRROR -> "Show this $device on a PC display, such as the TV. Everything you do appears there."
        Mode.SECOND_SCREEN -> "Give the TV its own Android desktop, used with a mouse and keyboard."
    }

@Composable
fun ModeCard(mode: Mode, selected: Boolean, enabled: Boolean, badge: String?, onClick: () -> Unit, modifier: Modifier = Modifier) {
    val colors = MaterialTheme.colorScheme
    Card(
        onClick = onClick,
        enabled = enabled,
        modifier = modifier,
        shape = MaterialTheme.shapes.extraLarge,
        colors = CardDefaults.cardColors(
            containerColor = blended(if (selected) colors.primaryContainer else colors.surfaceContainerHigh),
            disabledContainerColor = colors.surfaceContainer,
        ),
        border = if (selected) BorderStroke(2.dp, colors.primary) else null,
    ) {
        val narrow = LocalNarrow.current
        Column(Modifier.padding(if (narrow) Space.l else 20.dp), verticalArrangement = Arrangement.spacedBy(if (narrow) Space.s else Space.m)) {
            Row(horizontalArrangement = Arrangement.spacedBy(Space.m), verticalAlignment = Alignment.CenterVertically) {
                Box(
                    Modifier.size(if (narrow) 40.dp else 48.dp).clip(CircleShape)
                        .background(blended(if (selected) colors.primary else colors.secondaryContainer)),
                    contentAlignment = Alignment.Center,
                ) {
                    Icon(mode.icon, null, tint = if (selected) colors.onPrimary else colors.onSecondaryContainer)
                }
                if (narrow) Text(mode.title, Modifier.weight(1f), style = MaterialTheme.typography.titleMedium) else Spacer(Modifier.weight(1f))
                if (selected) Icon(Icons.Rounded.Check, null, tint = colors.primary)
                badge?.let { Pill(it) }
            }
            if (!narrow) Text(mode.title, style = MaterialTheme.typography.titleLarge)
            Text(mode.blurb(LocalDevice.current), style = MaterialTheme.typography.bodyMedium, color = colors.onSurfaceVariant)
        }
    }
}

@Composable
fun Pill(text: String) {
    Surface(shape = CircleShape, color = MaterialTheme.colorScheme.tertiaryContainer) {
        Text(
            text, Modifier.padding(horizontal = 10.dp, vertical = 4.dp),
            style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onTertiaryContainer,
        )
    }
}

/** The PC and its state in short; opens the Devices page. */
@Composable
fun ConnectionButton(state: ConnectionState, onClick: () -> Unit) {
    val status = LocalStatusColors.current
    val dot = when (state) {
        is ConnectionState.Connected -> status.good
        ConnectionState.NotPaired, is ConnectionState.AuthFailed -> status.problem
        ConnectionState.Connecting, is ConnectionState.Disconnected -> status.waiting
        ConnectionState.Idle -> status.off
    }
    FilledTonalButton(onClick = onClick, contentPadding = PaddingValues(start = Space.l, end = Space.m)) {
        Box(Modifier.size(10.dp).clip(CircleShape).background(blended(dot)))
        Spacer(Modifier.width(Space.s))
        Text(connectionLabel(state), Modifier.widthIn(max = 200.dp), maxLines = 1, overflow = TextOverflow.Ellipsis)
        Icon(Icons.AutoMirrored.Rounded.KeyboardArrowRight, null, Modifier.size(20.dp))
    }
}

@Composable
fun StatusChip(state: ConnectionState) {
    val status = LocalStatusColors.current
    val (dot, text) = when (state) {
        is ConnectionState.Connected -> status.good to ((if (state.wireless) "Connected over Wi-Fi" else "Connected over USB") + (state.rttMs?.let { " · %.0f ms".format(it) } ?: ""))
        ConnectionState.NotPaired -> status.problem to "Not paired"
        is ConnectionState.AuthFailed -> status.problem to "Pairing rejected: pair again"
        ConnectionState.Connecting -> status.waiting to "Connecting…"
        ConnectionState.Idle -> status.off to "Disconnected"
        is ConnectionState.Disconnected -> status.waiting to "Waiting for the PC"
    }
    Surface(shape = CircleShape, color = MaterialTheme.colorScheme.surfaceContainerHighest) {
        Row(Modifier.padding(horizontal = 14.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(10.dp).clip(CircleShape).background(blended(dot)))
            Spacer(Modifier.width(8.dp))
            Text(text, style = MaterialTheme.typography.labelLarge)
        }
    }
}

@Composable
fun SectionTitle(text: String) {
    Text(text, style = MaterialTheme.typography.titleMedium, color = MaterialTheme.colorScheme.primary)
}

fun soundIcon(kind: String): ImageVector = when (kind) {
    "hdmi" -> Icons.Rounded.Tv
    "bluetooth" -> Icons.Rounded.Bluetooth
    "builtin" -> Icons.Rounded.Laptop
    "tablet" -> Icons.Rounded.TabletAndroid
    else -> Icons.Rounded.Speaker
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun SoundChooser(outputs: List<SoundOutput>, onChoose: (String) -> Unit) {
    if (outputs.isEmpty()) {
        Text("The PC has not listed its speakers yet.", color = MaterialTheme.colorScheme.onSurfaceVariant)
        return
    }
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        for (o in outputs) {
            FilterChip(
                selected = o.isDefault,
                onClick = { if (!o.isDefault) onChoose(o.id) },
                label = { Text(o.name) },
                leadingIcon = { Icon(soundIcon(o.kind), null, Modifier.size(FilterChipDefaults.IconSize)) },
            )
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun DisplayChooser(displays: List<DisplayInfo>, selected: String?, onChoose: (String) -> Unit) {
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        for (d in displays) {
            FilterChip(
                selected = d.id == selected,
                onClick = { onChoose(d.id) },
                label = { Text("${d.name} · ${d.width}×${d.height}") },
                leadingIcon = {
                    Icon(if (d.name.contains("Built-in")) Icons.Rounded.Laptop else Icons.Rounded.Tv, null, Modifier.size(FilterChipDefaults.IconSize))
                },
            )
        }
    }
}

@Composable
fun QualityChooser(quality: MirrorQuality, onChoose: (MirrorQuality) -> Unit) {
    Choice(MirrorQuality.entries.map { it to it.name.lowercase().replaceFirstChar(Char::uppercase) }, quality, onChoose)
    Detail(
        when (quality) {
            MirrorQuality.BALANCED -> "1080p at 30 frames per second."
            MirrorQuality.SMOOTH -> "1080p at 60 frames per second, for video and games."
            MirrorQuality.SHARP -> "Full resolution at 30 frames per second, for reading."
        },
    )
}

/** A few short choices in one row; [Detail] below says what the chosen one means. */
@Composable
private fun <T> Choice(all: List<Pair<T, String>>, chosen: T, onChoose: (T) -> Unit) {
    SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
        for ((i, choice) in all.withIndex()) {
            val selected = choice.first == chosen
            SegmentedButton(
                selected = selected,
                onClick = { onChoose(choice.first) },
                shape = SegmentedButtonDefaults.itemShape(i, all.size),
                icon = { if (!LocalNarrow.current) SegmentedButtonDefaults.Icon(selected) },
            ) { Text(choice.second, maxLines = 1) }
        }
    }
}

@Composable
private fun Detail(text: String) =
    Text(text, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)

@Composable
fun DeviceSoundTitle() = SectionTitle("${LocalDevice.current.replaceFirstChar(Char::uppercase)} sound plays on")

/** "Tablet sound plays on": the tablet itself, or any PC output except the tablet's own sink. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun TabletSoundChooser(outputs: List<SoundOutput>, current: String, state: String, onChoose: (String) -> Unit) {
    // On the PC the tablet's sound follows the PC's output, so the highlighted chip is the
    // PC's current output: the same one GNOME's sound menu shows.
    val onPc = current != "tablet" && (state == "playing" || state == "starting")
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        FilterChip(
            selected = !onPc,
            onClick = { if (onPc) onChoose("tablet") },
            label = { Text("This ${LocalDevice.current}") },
            leadingIcon = { Icon(Icons.Rounded.TabletAndroid, null, Modifier.size(FilterChipDefaults.IconSize)) },
        )
        for (o in outputs.filter { it.kind != "tablet" }) {
            val selected = onPc && o.isDefault
            FilterChip(
                selected = selected,
                onClick = { if (!selected) onChoose(o.id) },
                label = { Text(o.name) },
                leadingIcon = { Icon(soundIcon(o.kind), null, Modifier.size(FilterChipDefaults.IconSize)) },
            )
        }
    }
    val note = when (state) {
        "starting" -> "Moving the ${LocalDevice.current}'s sound…"
        "playing" -> "The ${LocalDevice.current} is silent; its sound plays wherever the PC's sound goes (also set from the PC's sound menu)."
        "failed" -> "Could not move the ${LocalDevice.current}'s sound."
        else -> null
    }
    note?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant) }
}

@Composable
fun TvSizeChooser(size: String, onChoose: (String) -> Unit) {
    Choice(listOf("compact" to "Compact", "comfortable" to "Medium", "large" to "Large"), size, onChoose)
    Detail(
        when (size) {
            "compact" -> "As on a desktop, for use from nearby."
            "comfortable" -> "Between the two."
            else -> "As on a TV, for use from the sofa."
        },
    )
}

/** The top of the page of a running mode: where it is shown, how it goes, and how to stop it. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun RunningPanel(mode: Mode, display: String, status: String, stopLabel: String, onStop: () -> Unit, onApps: () -> Unit) {
    val colors = MaterialTheme.colorScheme
    Panel {
        Row(horizontalArrangement = Arrangement.spacedBy(Space.l), verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(if (LocalNarrow.current) 48.dp else 64.dp).clip(CircleShape).background(colors.primary), contentAlignment = Alignment.Center) {
                Icon(mode.icon, null, tint = colors.onPrimary)
            }
            Column(Modifier.weight(1f)) {
                Text(display, style = MaterialTheme.typography.titleLarge)
                Text(status, color = colors.onSurfaceVariant)
            }
        }
        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.m)) {
            FilledTonalButton(onClick = onApps) {
                Icon(Icons.Rounded.Apps, null)
                Spacer(Modifier.width(Space.s))
                Text("Back to my apps")
            }
            Button(onClick = onStop, colors = ButtonDefaults.buttonColors(containerColor = colors.error, contentColor = colors.onError)) {
                Icon(Icons.Rounded.Stop, null)
                Spacer(Modifier.width(Space.s))
                Text(stopLabel)
            }
        }
    }
}

/** Streaming services we can hand to the PC's browser (MODES_SECOND_SCREEN_PLAN.md §2). */
val STREAMING_SITES = listOf(
    "Netflix" to "https://www.netflix.com/",
    "Hotstar" to "https://www.hotstar.com/",
    "Prime Video" to "https://www.primevideo.com/",
)

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun SecureAppsNote(canOpenOnPc: Boolean, onOpen: (String) -> Unit) {
    Card(
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainerHighest),
        shape = MaterialTheme.shapes.large,
    ) {
        Column(Modifier.padding(16.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Rounded.Lock, null, tint = MaterialTheme.colorScheme.tertiary)
                Spacer(Modifier.width(10.dp))
                Text("Netflix, Hotstar, Prime Video and banking apps stay black", style = MaterialTheme.typography.titleSmall)
            }
            Spacer(Modifier.height(6.dp))
            Text(
                "They block screen sharing to protect their content. Watch them on the TV through the PC's browser instead:",
                style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            if (canOpenOnPc) {
                Spacer(Modifier.height(10.dp))
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    for ((name, url) in STREAMING_SITES) {
                        AssistChip(
                            onClick = { onOpen(url) },
                            label = { Text("Open $name on the PC") },
                            leadingIcon = { Icon(Icons.AutoMirrored.Rounded.OpenInNew, null, Modifier.size(18.dp)) },
                        )
                    }
                }
                Text(
                    "It opens in the PC's browser; drag the window onto the TV and press F11.",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(top = 6.dp),
                )
            }
        }
    }
}
