package local.padbridge.client.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Menu
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp

/** The page is as narrow as a phone held upright: put things below each other. */
val LocalNarrow = compositionLocalOf { false }

/** What this device is called in the texts: "tablet" or "phone". */
val LocalDevice = compositionLocalOf { "tablet" }

private val NARROW_BELOW = 600.dp

/**
 * The frame of every page except the video: margins, scrolling, and a comfortable line length.
 * [action] is what the page is for: right below the content, and always in view when that scrolls.
 */
@Composable
fun Page(maxWidth: Dp = 960.dp, action: (@Composable () -> Unit)? = null, content: @Composable ColumnScope.() -> Unit) {
    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.surface) {
        BoxWithConstraints(Modifier.safeDrawingPadding()) {
            val narrow = this.maxWidth < NARROW_BELOW
            CompositionLocalProvider(LocalNarrow provides narrow) {
                val side = if (narrow) Space.l else Space.xxl
                val scroll = rememberScrollState()
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    Box(Modifier.weight(1f, fill = action == null).fillMaxWidth().verticalScroll(scroll), contentAlignment = Alignment.TopCenter) {
                        Column(
                            Modifier.widthIn(max = maxWidth).fillMaxWidth()
                                .padding(horizontal = side, vertical = if (narrow) Space.m else Space.xl),
                            verticalArrangement = Arrangement.spacedBy(Space.l), content = content,
                        )
                    }
                    if (action != null) {
                        if (scroll.canScrollForward || scroll.canScrollBackward) HorizontalDivider()
                        Box(Modifier.widthIn(max = maxWidth).fillMaxWidth().padding(horizontal = side, vertical = Space.m)) { action() }
                    }
                }
            }
        }
    }
}

/** The page's name, with the button of the side panel where that is hidden, and what belongs at the other end. */
@Composable
fun PageHeader(title: String, trailing: @Composable () -> Unit = {}) {
    Row(
        Modifier.fillMaxWidth().heightIn(min = 48.dp),
        horizontalArrangement = Arrangement.spacedBy(Space.s), verticalAlignment = Alignment.CenterVertically,
    ) {
        PanelButton()
        Text(
            title, Modifier.weight(1f).semantics { heading() }, style = MaterialTheme.typography.headlineSmall,
            maxLines = 1, overflow = TextOverflow.Ellipsis,
        )
        trailing()
    }
}

@Composable
fun PanelButton() {
    LocalOpenPanel.current?.let { open -> IconButton(onClick = open) { Icon(Icons.Rounded.Menu, "Menu") } }
}

/** A group of settings or facts that belong together. */
@Composable
fun Panel(modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    Card(
        modifier.fillMaxWidth(), shape = MaterialTheme.shapes.extraLarge,
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainer),
    ) {
        Column(
            Modifier.padding(if (LocalNarrow.current) Space.l else Space.xl),
            verticalArrangement = Arrangement.spacedBy(Space.m), content = content,
        )
    }
}
