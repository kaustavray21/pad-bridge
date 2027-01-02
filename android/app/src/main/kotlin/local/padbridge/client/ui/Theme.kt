package local.padbridge.client.ui

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.dynamicDarkColorScheme
import androidx.compose.material3.dynamicLightColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp

/** Light or dark, as the user wants it. */
enum class ThemeChoice(val label: String) {
    SYSTEM("System"), LIGHT("Light"), DARK("Dark");

    fun isDark(system: Boolean): Boolean = when (this) {
        SYSTEM -> system
        LIGHT -> false
        DARK -> true
    }

    companion object {
        /** A stored name; [SYSTEM] if there is none, or one from another version. */
        fun from(name: String?): ThemeChoice = entries.firstOrNull { it.name == name } ?: SYSTEM
    }
}

/** The distances every page uses. */
object Space {
    val xs = 4.dp
    val s = 8.dp
    val m = 12.dp
    val l = 16.dp
    val xl = 24.dp
    val xxl = 32.dp
}

/** Colours that mean something, which Material's schemes do not have. */
data class StatusColors(val good: Color, val waiting: Color, val problem: Color, val off: Color)

private val darkStatus = StatusColors(Color(0xFF81C995), Color(0xFFFDD663), Color(0xFFF28B82), Color(0xFF9AA0A6))
private val lightStatus = StatusColors(Color(0xFF1E8E3E), Color(0xFFE37400), Color(0xFFD93025), Color(0xFF80868B))

val LocalStatusColors = staticCompositionLocalOf { darkStatus }

private val shapes = Shapes(
    small = RoundedCornerShape(8.dp),
    medium = RoundedCornerShape(12.dp),
    large = RoundedCornerShape(16.dp),
    extraLarge = RoundedCornerShape(24.dp),
)

private val typography = Typography().run {
    copy(
        headlineSmall = headlineSmall.copy(fontWeight = FontWeight.SemiBold),
        titleLarge = titleLarge.copy(fontWeight = FontWeight.SemiBold),
    )
}

/** Material You colours from the wallpaper (Android 12+), else Konkatter's blue. */
@Composable
fun PadBridgeTheme(choice: ThemeChoice = ThemeChoice.SYSTEM, content: @Composable () -> Unit) {
    val dark = choice.isDark(isSystemInDarkTheme())
    val context = LocalContext.current
    val scheme = runCatching { if (dark) dynamicDarkColorScheme(context) else dynamicLightColorScheme(context) }.getOrElse {
        if (dark) {
            darkColorScheme(primary = Color(0xFF8AB4F8), secondary = Color(0xFF9FA8DA), tertiary = Color(0xFF80CBC4))
        } else {
            lightColorScheme(primary = Color(0xFF1A5FB4), secondary = Color(0xFF4F5B92), tertiary = Color(0xFF00696B))
        }
    }
    CompositionLocalProvider(LocalStatusColors provides if (dark) darkStatus else lightStatus) {
        MaterialTheme(colorScheme = scheme, shapes = shapes, typography = typography, content = content)
    }
}
