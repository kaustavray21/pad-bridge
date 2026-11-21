package local.padbridge.client

import android.content.Context
import java.util.Base64
import local.padbridge.client.protocol.Credentials

/**
 * Pairing key in app-private storage. Wrapping it with the Android Keystore is planned
 * for packaging hardening (Phase 7).
 */
class PairingStore(context: Context) {
    private val prefs = context.getSharedPreferences("pairing", Context.MODE_PRIVATE)

    fun load(): Credentials? {
        val keyId = prefs.getString(KEY_ID, null) ?: return null
        val key = prefs.getString(KEY, null)?.let { Base64.getDecoder().decode(it) } ?: return null
        return Credentials(keyId, key)
    }

    fun save(keyId: String, key: ByteArray): Boolean = prefs.edit()
        .putString(KEY_ID, keyId)
        .putString(KEY, Base64.getEncoder().encodeToString(key))
        .commit()

    private companion object {
        const val KEY_ID = "key_id"
        const val KEY = "key"
    }
}
