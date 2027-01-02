package local.padbridge.client.tv

import android.content.ComponentName
import android.content.Intent
import android.content.ServiceConnection
import android.os.Bundle
import android.os.IBinder
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Slider
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import java.text.DateFormat
import java.util.Date
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import local.padbridge.client.AppSettings
import local.padbridge.client.PadBridgeService
import local.padbridge.client.protocol.ConnectionState
import local.padbridge.client.ui.LaunchableApp
import local.padbridge.client.ui.PadBridgeTheme
import local.padbridge.client.ui.Space
import local.padbridge.client.ui.ThemeChoice
import local.padbridge.client.ui.icons.Apps
import local.padbridge.client.ui.icons.History
import local.padbridge.client.ui.icons.VolumeUp
import local.padbridge.client.ui.soundIcon

/**
 * Konkatter's home screen for the second screen (started there by the PC over adb). It
 * replaces OxygenOS's cramped drawer: a clock, search, the apps recently opened on the TV,
 * and all apps, sized for a mouse. Apps open on this same display.
 * Started with `--es show recents`, it opens on the recent apps.
 */
class TvLauncherActivity : ComponentActivity(), PadBridgeService.Listener {
    private var view by mutableStateOf(View.HOME)
    private var recents by mutableStateOf(emptyList<String>())
    /** What is searched for. Gone once an app opens or Home is pressed, so all apps show again. */
    private var query by mutableStateOf("")
    private var theme by mutableStateOf(ThemeChoice.SYSTEM)
    /** The Konkatter connection (same app): sound outputs and volume for the TV's sound menu. */
    private var service: PadBridgeService? = null
    private var connected by mutableStateOf<ConnectionState.Connected?>(null)
    private val serviceConnection = object : ServiceConnection {
        override fun onServiceConnected(name: ComponentName, binder: IBinder) {
            service = (binder as PadBridgeService.LocalBinder).service.also { it.addListener(this@TvLauncherActivity) }
        }

        override fun onServiceDisconnected(name: ComponentName) {
            service = null
        }
    }

    override fun onState(state: ConnectionState) {
        connected = state as? ConnectionState.Connected
    }

    override fun onStart() {
        super.onStart()
        theme = AppSettings(this).theme
        bindService(Intent(this, PadBridgeService::class.java), serviceConnection, BIND_AUTO_CREATE)
    }

    override fun onStop() {
        service?.removeListener(this)
        service = null
        unbindService(serviceConnection)
        super.onStop()
    }

    private enum class View { HOME, RECENTS }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        handle(intent)
        setContent { PadBridgeTheme(theme) { Launcher() } }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handle(intent)
    }

    override fun onResume() {
        super.onResume()
        recents = TvApps.recents(this)
    }

    private fun handle(intent: Intent?) {
        query = ""
        view = if (intent?.getStringExtra(EXTRA_SHOW) == "recents") View.RECENTS else View.HOME
    }

    private fun open(app: LaunchableApp) {
        val displayId = display?.displayId ?: return
        if (!TvApps.open(this, app.packageName, displayId)) return
        query = ""
        recents = TvApps.recents(this)
    }

    @Composable
    private fun Launcher() {
        val density = resources.displayMetrics.density
        val apps by produceState(emptyList<LaunchableApp>()) {
            value = withContext(Dispatchers.Default) { TvApps.launchable(this@TvLauncherActivity, (56 * density).toInt()) }
        }
        val colors = MaterialTheme.colorScheme
        val byPackage = apps.associateBy { it.packageName }
        val recentApps = recents.mapNotNull { byPackage[it] }
        val shown = if (query.isBlank()) apps else apps.filter { it.label.contains(query.trim(), ignoreCase = true) }
        Surface(Modifier.fillMaxSize()) {
            Box(Modifier.fillMaxSize().background(Brush.verticalGradient(listOf(colors.surfaceContainerHighest, colors.surface)))) {
                Column(Modifier.fillMaxSize().padding(horizontal = 48.dp, vertical = Space.xxl)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Clock()
                        Spacer(Modifier.weight(1f))
                        SoundMenu()
                        Spacer(Modifier.width(8.dp))
                        FilterChip(
                            selected = view == View.HOME, onClick = { view = View.HOME },
                            label = { Text("All apps") }, leadingIcon = { Icon(Icons.Rounded.Apps, null) },
                        )
                        Spacer(Modifier.width(8.dp))
                        FilterChip(
                            selected = view == View.RECENTS, onClick = { view = View.RECENTS },
                            label = { Text("Recent apps") }, leadingIcon = { Icon(Icons.Rounded.History, null) },
                        )
                        Spacer(Modifier.width(16.dp))
                        OutlinedTextField(
                            value = query, onValueChange = { query = it; view = View.HOME },
                            placeholder = { Text("Search apps") }, singleLine = true,
                            leadingIcon = { Icon(Icons.Rounded.Search, null) },
                            modifier = Modifier.width(320.dp),
                        )
                    }
                    Spacer(Modifier.height(24.dp))
                    if (view == View.RECENTS) {
                        RecentApps(recentApps)
                    } else {
                        LazyVerticalGrid(
                            columns = GridCells.Adaptive(132.dp),
                            horizontalArrangement = Arrangement.spacedBy(12.dp),
                            verticalArrangement = Arrangement.spacedBy(12.dp),
                            contentPadding = PaddingValues(bottom = 24.dp),
                        ) {
                            if (recentApps.isNotEmpty() && query.isBlank()) {
                                item(span = { GridItemSpan(maxLineSpan) }) {
                                    Column {
                                        Text("Recent on this screen", style = MaterialTheme.typography.titleMedium, color = colors.primary)
                                        Spacer(Modifier.height(8.dp))
                                        LazyRow(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                                            items(recentApps, key = { "r-" + it.packageName }) { AppTile(it, highlighted = true) }
                                        }
                                        Spacer(Modifier.height(12.dp))
                                        Text("All apps", style = MaterialTheme.typography.titleMedium, color = colors.primary)
                                    }
                                }
                            }
                            items(shown, key = { it.packageName }) { AppTile(it) }
                        }
                    }
                }
            }
        }
    }

    @Composable
    private fun RecentApps(recentApps: List<LaunchableApp>) {
        val colors = MaterialTheme.colorScheme
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Recent apps on this screen", style = MaterialTheme.typography.headlineSmall)
            Spacer(Modifier.weight(1f))
            if (recentApps.isNotEmpty()) {
                TextButton(onClick = { TvApps.clearRecents(this@TvLauncherActivity); recents = emptyList() }) { Text("Clear") }
            }
        }
        Spacer(Modifier.height(16.dp))
        if (recentApps.isEmpty()) {
            Text("Apps you open here will appear in this list.", color = colors.onSurfaceVariant)
            return
        }
        LazyVerticalGrid(
            columns = GridCells.Adaptive(220.dp),
            horizontalArrangement = Arrangement.spacedBy(16.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            items(recentApps, key = { it.packageName }) { app ->
                Card(
                    onClick = { open(app) }, shape = MaterialTheme.shapes.extraLarge,
                    colors = CardDefaults.cardColors(containerColor = colors.surfaceContainerHigh),
                ) {
                    Row(Modifier.padding(20.dp), verticalAlignment = Alignment.CenterVertically) {
                        app.icon?.let { Image(it, null, Modifier.size(64.dp)) }
                        Spacer(Modifier.width(16.dp))
                        Text(app.label, style = MaterialTheme.typography.titleMedium, maxLines = 2, overflow = TextOverflow.Ellipsis)
                    }
                }
            }
        }
    }

    @Composable
    private fun AppTile(app: LaunchableApp, highlighted: Boolean = false) {
        val colors = MaterialTheme.colorScheme
        Card(
            onClick = { open(app) },
            modifier = Modifier.width(132.dp),
            shape = MaterialTheme.shapes.large,
            colors = CardDefaults.cardColors(
                containerColor = if (highlighted) colors.secondaryContainer else colors.surfaceContainer,
            ),
        ) {
            Column(Modifier.fillMaxWidth().padding(vertical = 14.dp, horizontal = 8.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                app.icon?.let { Image(it, null, Modifier.size(56.dp)) } ?: Box(Modifier.size(56.dp))
                Spacer(Modifier.height(8.dp))
                Text(
                    app.label, style = MaterialTheme.typography.labelLarge, maxLines = 2,
                    overflow = TextOverflow.Ellipsis, textAlign = TextAlign.Center,
                )
            }
        }
    }

    /**
     * Where the tablet's sound plays, chosen from the TV: the same single choice as on the
     * tablet (a PC output also becomes the PC's output), plus the PC's volume.
     */
    @Composable
    private fun SoundMenu() {
        val state = connected ?: return
        if ("audio.tablet_capture" !in state.session.capabilities) return
        var open by remember { mutableStateOf(false) }
        val onPc = state.tabletAudio.output != "tablet" && state.tabletAudio.state in setOf("playing", "starting")
        val outputs = state.soundOutputs.filter { it.kind != "tablet" }
        val current = if (onPc) outputs.firstOrNull { it.isDefault }?.name ?: "PC" else "Tablet"
        Box {
            AssistChip(
                onClick = { open = true },
                label = { Text("Sound: $current") },
                leadingIcon = { Icon(Icons.AutoMirrored.Rounded.VolumeUp, null) },
            )
            DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
                DropdownMenuItem(
                    text = { Text("Tablet speakers / its Bluetooth") },
                    leadingIcon = { Icon(soundIcon("tablet"), null) },
                    trailingIcon = { if (!onPc) Icon(Icons.Rounded.Check, null) },
                    onClick = { service?.connection?.setTabletAudio("tablet"); open = false },
                )
                for (o in outputs) {
                    val chosen = onPc && o.isDefault
                    DropdownMenuItem(
                        text = { Text(o.name) },
                        leadingIcon = { Icon(soundIcon(o.kind), null) },
                        trailingIcon = { if (chosen) Icon(Icons.Rounded.Check, null) },
                        onClick = { if (!chosen) service?.connection?.setTabletAudio(o.id); open = false },
                    )
                }
                state.volume?.let { v ->
                    HorizontalDivider()
                    Row(Modifier.padding(horizontal = 16.dp, vertical = 8.dp).width(320.dp), verticalAlignment = Alignment.CenterVertically) {
                        Text("PC volume", style = MaterialTheme.typography.labelLarge)
                        Spacer(Modifier.width(12.dp))
                        Slider(
                            value = v.level.toFloat(),
                            onValueChange = { service?.connection?.setVolume(it.toDouble().coerceIn(0.0, 1.0), null) },
                            modifier = Modifier.weight(1f),
                        )
                        Text("${v.percent}%", Modifier.width(48.dp), textAlign = TextAlign.End)
                    }
                }
            }
        }
    }

    @Composable
    private fun Clock() {
        var now by remember { mutableStateOf(Date()) }
        LaunchedEffect(Unit) {
            while (true) {
                now = Date()
                delay(10_000)
            }
        }
        Column {
            Text(DateFormat.getTimeInstance(DateFormat.SHORT).format(now), style = MaterialTheme.typography.displaySmall, fontWeight = FontWeight.Light)
            Text(DateFormat.getDateInstance(DateFormat.FULL).format(now), color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }

    companion object {
        const val EXTRA_SHOW = "show"
    }
}
