package local.padbridge.client

import android.content.Context
import java.util.Base64
import local.padbridge.client.protocol.Credentials
import local.padbridge.client.protocol.HostAddress

/**
 * The paired PC in app-private storage: its key, its certificate fingerprint for Wi-Fi, and
 * where it was last seen. Wrapping the key with the Android Keystore is planned for packaging
 * hardening (Phase 7).
 */
class PairingStore(context: Context) {
    private val prefs = context.getSharedPreferences("pairing", Context.MODE_PRIVATE)

    fun load(): Credentials? {
        val keyId = prefs.getString(KEY_ID, null) ?: return null
        val key = prefs.getString(KEY, null)?.let { Base64.getDecoder().decode(it) } ?: return null
        return Credentials(keyId, key, prefs.getString(FINGERPRINT, null)?.let { Base64.getDecoder().decode(it) })
    }

    /** Without a [fingerprint] (an older PC) the device is paired for USB only. */
    fun save(keyId: String, key: ByteArray, fingerprint: ByteArray?): Boolean {
        val encoded = fingerprint?.let { Base64.getEncoder().encodeToString(it) }
        val edit = prefs.edit()
            .putString(KEY_ID, keyId)
            .putString(KEY, Base64.getEncoder().encodeToString(key))
            .putString(FINGERPRINT, encoded)
        if (encoded != prefs.getString(FINGERPRINT, null)) edit.remove(ADDRESS) // another PC
        return edit.commit()
    }

    /** Where the PC last answered over Wi-Fi, for networks that block discovery. */
    var address: HostAddress?
        get() = prefs.getString(ADDRESS, null)?.let(HostAddress::parse)
        set(value) = prefs.edit().putString(ADDRESS, value?.toString()).apply()

    private companion object {
        const val KEY_ID = "key_id"
        const val KEY = "key"
        const val FINGERPRINT = "host_fp"
        const val ADDRESS = "host_address"
    }
}
