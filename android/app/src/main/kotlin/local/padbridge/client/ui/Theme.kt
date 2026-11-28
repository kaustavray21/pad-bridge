package local.padbridge.client.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.dynamicDarkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext

/** Material You colours from the wallpaper (Android 12+), always dark: this is a screen app. */
@Composable
fun PadBridgeTheme(content: @Composable () -> Unit) {
    val context = LocalContext.current
    val scheme = runCatching { dynamicDarkColorScheme(context) }.getOrElse {
        darkColorScheme(primary = Color(0xFF8AB4F8), secondary = Color(0xFF9FA8DA), tertiary = Color(0xFF80CBC4))
    }
    MaterialTheme(colorScheme = scheme, content = content)
}
