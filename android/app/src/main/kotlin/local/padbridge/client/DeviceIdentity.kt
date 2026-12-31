package local.padbridge.client

import android.content.Context
import android.os.Build
import android.provider.Settings
import java.security.SecureRandom
import local.padbridge.client.protocol.ClientDevice

/**
 * What PCs see of this device: a random ID made on first use (never the serial number or
 * another hardware ID) and a name, which starts as the one in Android's settings.
 */
class DeviceIdentity(private val context: Context) {
    private val prefs = context.getSharedPreferences("device", Context.MODE_PRIVATE)

    val id: String
        get() = prefs.getString(ID, null) ?: ByteArray(8).also { SecureRandom().nextBytes(it) }
            .joinToString("") { "%02x".format(it) }.also { prefs.edit().putString(ID, it).apply() }

    /** Setting it to blank goes back to Android's name. */
    var name: String
        get() = prefs.getString(NAME, null) ?: systemName()
        set(value) {
            val clean = value.filterNot(Char::isISOControl).trim().take(ClientDevice.MAX_NAME)
            prefs.edit().putString(NAME, clean.takeIf { it.isNotEmpty() && it != systemName() }).apply()
        }

    fun describe() = ClientDevice(Build.MODEL, Build.VERSION.SDK_INT, id, name)

    private fun systemName(): String =
        Settings.Global.getString(context.contentResolver, Settings.Global.DEVICE_NAME)?.trim()?.take(ClientDevice.MAX_NAME)
            ?.ifEmpty { null } ?: Build.MODEL

    private companion object {
        const val ID = "id"
        const val NAME = "name"
    }
}
