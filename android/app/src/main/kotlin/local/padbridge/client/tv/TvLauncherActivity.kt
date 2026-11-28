package local.padbridge.client.tv

import android.content.Intent
import android.os.Bundle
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
import androidx.compose.material.icons.rounded.Apps
import androidx.compose.material.icons.rounded.History
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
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
import local.padbridge.client.ui.LaunchableApp
import local.padbridge.client.ui.PadBridgeTheme

/**
 * PadBridge's home screen for the second screen (started there by the PC over adb). It
 * replaces OxygenOS's cramped drawer: a clock, search, the apps recently opened on the TV,
 * and all apps, sized for a mouse. Apps open on this same display.
 * Started with `--es show recents`, it opens on the recent apps.
 */
class TvLauncherActivity : ComponentActivity() {
    private var view by mutableStateOf(View.HOME)
    private var recents by mutableStateOf(emptyList<String>())

    private enum class View { HOME, RECENTS }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        handle(intent)
        setContent { PadBridgeTheme { Launcher() } }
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
        view = if (intent?.getStringExtra(EXTRA_SHOW) == "recents") View.RECENTS else View.HOME
    }

    private fun open(app: LaunchableApp) {
        val displayId = display?.displayId ?: return
        if (TvApps.open(this, app.packageName, displayId)) recents = TvApps.recents(this)
    }

    @Composable
    private fun Launcher() {
        val density = resources.displayMetrics.density
        val apps by produceState(emptyList<LaunchableApp>()) {
            value = withContext(Dispatchers.Default) { TvApps.launchable(this@TvLauncherActivity, (56 * density).toInt()) }
        }
        var query by remember { mutableStateOf("") }
        val colors = MaterialTheme.colorScheme
        val byPackage = apps.associateBy { it.packageName }
        val recentApps = recents.mapNotNull { byPackage[it] }
        val shown = if (query.isBlank()) apps else apps.filter { it.label.contains(query.trim(), ignoreCase = true) }
        Surface(Modifier.fillMaxSize()) {
            Box(Modifier.fillMaxSize().background(Brush.verticalGradient(listOf(colors.surfaceContainerHighest, colors.surface)))) {
                Column(Modifier.fillMaxSize().padding(horizontal = 48.dp, vertical = 32.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Clock()
                        Spacer(Modifier.weight(1f))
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
