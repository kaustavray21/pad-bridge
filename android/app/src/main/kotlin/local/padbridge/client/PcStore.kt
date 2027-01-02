package local.padbridge.client

import android.content.Context
import java.util.Base64
import local.padbridge.client.protocol.Credentials
import local.padbridge.client.protocol.HostAddress

/**
 * The paired PCs in app-private storage. Any thread. Wrapping the keys with the Android
 * Keystore is planned for packaging hardening (Phase 7).
 */
class PcStore(context: Context) {
    private val prefs = context.getSharedPreferences("pairing", Context.MODE_PRIVATE)

    fun load(): List<Pc> = synchronized(LOCK) {
        prefs.getString(PCS, null)?.let(PcBook::fromJson) ?: moveOldPairing()
    }

    /** The key ID of the one PC this device belongs to, or null if the user has to choose. */
    fun selected(): String? = synchronized(LOCK) {
        if (!prefs.contains(SELECTED)) {
            val first = PcBook.firstSelected(load()) ?: return null
            prefs.edit().putString(SELECTED, first).commit()
        }
        prefs.getString(SELECTED, null)?.ifEmpty { null }
    }

    fun select(keyId: String) = synchronized(LOCK) { prefs.edit().putString(SELECTED, keyId).commit() }

    /** [chosen] when the user paired with it on this device. Returns false if it could not be stored. */
    fun add(pc: Pc, chosen: Boolean): Boolean = synchronized(LOCK) {
        val before = load()
        val selected = PcBook.selectedAfter(before, selected(), pc, chosen)
        prefs.edit().putString(PCS, PcBook.toJson(PcBook.add(before, pc))).putString(SELECTED, selected).commit()
    }

    fun used(keyId: String, hostId: String?, name: String?, address: HostAddress?) = synchronized(LOCK) {
        save(PcBook.used(load(), keyId, hostId, name, address, System.currentTimeMillis()))
    }

    /** Selects no other PC in its place: that is up to the user. */
    fun forget(keyId: String) = synchronized(LOCK) {
        val selected = selected()?.takeIf { it != keyId }.orEmpty() // empty: none, and do not select one again
        prefs.edit().putString(PCS, PcBook.toJson(load().filter { it.keyId != keyId })).putString(SELECTED, selected).commit()
    }

    private fun save(pcs: List<Pc>): Boolean = prefs.edit().putString(PCS, PcBook.toJson(pcs)).commit()

    /** Versions before protocol 1.8 kept a single PC in separate entries. */
    private fun moveOldPairing(): List<Pc> {
        fun bytes(name: String) = prefs.getString(name, null)?.let { Base64.getDecoder().decode(it) }
        val keyId = prefs.getString("key_id", null) ?: return emptyList()
        val key = bytes("key") ?: return emptyList()
        val address = prefs.getString("host_address", null)?.let(HostAddress::parse)
        val pcs = listOf(Pc(Credentials(keyId, key, bytes("host_fp")), address = address))
        val moved = prefs.edit().putString(PCS, PcBook.toJson(pcs))
        for (old in listOf("key_id", "key", "host_fp", "host_address")) moved.remove(old)
        moved.commit() // one step: either the old entries or the new list exist
        return pcs
    }

    private companion object {
        val LOCK = Any()
        const val PCS = "pcs"
        const val SELECTED = "selected"
    }
}
