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

    /** Returns false if it could not be stored. */
    fun add(pc: Pc): Boolean = synchronized(LOCK) { save(PcBook.add(load(), pc)) }

    fun used(keyId: String, hostId: String?, name: String?, address: HostAddress?) = synchronized(LOCK) {
        save(PcBook.used(load(), keyId, hostId, name, address, System.currentTimeMillis()))
    }

    fun setAuto(keyId: String, on: Boolean) = synchronized(LOCK) {
        save(load().map { if (it.keyId == keyId) it.copy(auto = on) else it })
    }

    fun forget(keyId: String) = synchronized(LOCK) { save(load().filter { it.keyId != keyId }) }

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
    }
}
