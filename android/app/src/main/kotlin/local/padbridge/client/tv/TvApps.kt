package local.padbridge.client.tv

import android.app.ActivityOptions
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Canvas
import androidx.compose.ui.graphics.asImageBitmap
import local.padbridge.client.ui.LaunchableApp

/**
 * Apps for the second screen: the launchable apps, opening one on a given display, and the
 * "recent on the TV" list (newest first). The list lives in this app's preferences, so the
 * TV launcher and the tablet's second-screen page share it.
 */
object TvApps {
    private const val PREFS = "tv_recents"
    private const val KEY = "packages"
    const val MAX_RECENTS = 12

    fun recents(context: Context): List<String> =
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString(KEY, "").orEmpty()
            .split(',').filter { it.isNotBlank() }

    fun remember(context: Context, packageName: String) {
        val list = (listOf(packageName) + recents(context).filter { it != packageName }).take(MAX_RECENTS)
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putString(KEY, list.joinToString(",")).apply()
    }

    fun clearRecents(context: Context) {
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().remove(KEY).apply()
    }

    /** Apps with a launcher icon, sorted by name (this app left out). */
    fun launchable(context: Context, iconPx: Int): List<LaunchableApp> {
        val pm = context.packageManager
        val intent = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
        return pm.queryIntentActivities(intent, 0)
            .filter { it.activityInfo.packageName != context.packageName }
            .distinctBy { it.activityInfo.packageName }
            .map { info ->
                val icon = runCatching {
                    val d = info.loadIcon(pm)
                    Bitmap.createBitmap(iconPx, iconPx, Bitmap.Config.ARGB_8888).also {
                        d.setBounds(0, 0, iconPx, iconPx)
                        d.draw(Canvas(it))
                    }.asImageBitmap()
                }.getOrNull()
                LaunchableApp(info.activityInfo.packageName, info.loadLabel(pm).toString(), icon)
            }
            .sortedBy { it.label.lowercase() }
    }

    /**
     * Opens [packageName] on display [displayId] (an existing task comes to the front) and
     * remembers it. Returns false if Android refused.
     */
    fun open(context: Context, packageName: String, displayId: Int): Boolean {
        val launch = context.packageManager.getLaunchIntentForPackage(packageName) ?: return false
        launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_RESET_TASK_IF_NEEDED)
        val options = ActivityOptions.makeBasic().setLaunchDisplayId(displayId)
        return try {
            context.startActivity(launch, options.toBundle())
            remember(context, packageName)
            true
        } catch (e: SecurityException) {
            false
        } catch (e: android.content.ActivityNotFoundException) {
            false
        }
    }
}
