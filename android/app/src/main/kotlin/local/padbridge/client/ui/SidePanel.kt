package local.padbridge.client.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Devices
import androidx.compose.material.icons.rounded.Home
import androidx.compose.material.icons.rounded.LinkOff
import androidx.compose.material.icons.rounded.Settings
import androidx.compose.material3.DrawerValue
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalDrawerSheet
import androidx.compose.material3.ModalNavigationDrawer
import androidx.compose.material3.NavigationDrawerItem
import androidx.compose.material3.PermanentDrawerSheet
import androidx.compose.material3.Text
import androidx.compose.material3.rememberDrawerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch
import local.padbridge.client.R

/** Opens the side panel; null where it is always visible. */
val LocalOpenPanel = compositionLocalOf<(() -> Unit)?> { null }

private val PANEL_ALWAYS_FROM = 840.dp
private val PANEL_WIDTH = 232.dp

/** Puts the side panel beside [page] on a tablet, or in a drawer that slides over it on a phone. */
@Composable
fun WithSidePanel(ui: AppUi, actions: UiActions, page: @Composable () -> Unit) = BoxWithConstraints(Modifier.fillMaxSize()) {
    if (maxWidth >= PANEL_ALWAYS_FROM) {
        Row {
            PermanentDrawerSheet(Modifier.width(PANEL_WIDTH), drawerContainerColor = MaterialTheme.colorScheme.surfaceContainerLow) {
                PanelItems(ui, actions) {}
            }
            Box(Modifier.weight(1f)) { page() }
        }
        return@BoxWithConstraints
    }
    val drawer = rememberDrawerState(DrawerValue.Closed)
    val scope = rememberCoroutineScope()
    ModalNavigationDrawer(
        drawerState = drawer,
        drawerContent = {
            ModalDrawerSheet(Modifier.width(PANEL_WIDTH + 48.dp)) { PanelItems(ui, actions) { scope.launch { drawer.close() } } }
        },
    ) {
        CompositionLocalProvider(LocalOpenPanel provides { scope.launch { drawer.open() } }, content = page)
        // After the page, so that Back closes the drawer before it leaves the page.
        BackHandler(drawer.isOpen) { scope.launch { drawer.close() } }
    }
}

@Composable
private fun PanelItems(ui: AppUi, actions: UiActions, close: () -> Unit) {
    @Composable
    fun item(label: String, icon: ImageVector, selected: Boolean, onClick: () -> Unit) = NavigationDrawerItem(
        label = { Text(label) }, icon = { Icon(icon, null) }, selected = selected,
        onClick = { close(); onClick() }, modifier = Modifier.padding(horizontal = Space.m, vertical = 2.dp),
    )
    Column(Modifier.fillMaxHeight().verticalScroll(rememberScrollState()).padding(vertical = Space.m)) {
        Row(Modifier.padding(start = Space.m, bottom = Space.m), verticalAlignment = Alignment.CenterVertically) {
            Icon(painterResource(R.drawable.ic_launcher_foreground), null, Modifier.size(48.dp), tint = MaterialTheme.colorScheme.primary)
            Text("PadBridge", style = MaterialTheme.typography.titleLarge)
        }
        item("Home", Icons.Rounded.Home, ui.screen !in setOf(Screen.DEVICES, Screen.SETTINGS), actions::goHome)
        item("Devices", Icons.Rounded.Devices, ui.screen == Screen.DEVICES, actions::openDevices)
        item("Settings", Icons.Rounded.Settings, ui.screen == Screen.SETTINGS, actions::openSettings)
        if (ui.connected != null) {
            HorizontalDivider(Modifier.padding(horizontal = Space.xl, vertical = Space.s))
            item("Disconnect", Icons.Rounded.LinkOff, selected = false, onClick = actions::disconnect)
        }
        Spacer(Modifier.size(Space.s))
    }
}
