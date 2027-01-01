package local.padbridge.client

import android.app.UiModeManager
import android.content.Context
import local.padbridge.client.ui.ThemeChoice

/** The user's choices about the app itself. */
class AppSettings(private val context: Context) {
    private val prefs = context.getSharedPreferences("app", Context.MODE_PRIVATE)

    var theme: ThemeChoice
        get() = ThemeChoice.from(prefs.getString(THEME, null))
        set(value) {
            prefs.edit().putString(THEME, value.name).apply()
            // Android remembers this too, for the window it shows before the app has started.
            context.getSystemService(UiModeManager::class.java).setApplicationNightMode(
                when (value) {
                    ThemeChoice.SYSTEM -> UiModeManager.MODE_NIGHT_AUTO
                    ThemeChoice.LIGHT -> UiModeManager.MODE_NIGHT_NO
                    ThemeChoice.DARK -> UiModeManager.MODE_NIGHT_YES
                },
            )
        }

    /** Offer the small keyboard when a text box on the PC picture is tapped. */
    var keyboard: Boolean
        get() = prefs.getBoolean(KEYBOARD, true)
        set(value) = prefs.edit().putBoolean(KEYBOARD, value).apply()

    private companion object {
        const val KEYBOARD = "keyboard"
        const val THEME = "theme"
    }
}
