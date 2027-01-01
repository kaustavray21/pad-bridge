package local.padbridge.client

import java.util.Base64
import local.padbridge.client.protocol.Credentials
import local.padbridge.client.protocol.HostAddress
import org.json.JSONArray
import org.json.JSONObject

/** A paired PC: its secrets, and what the user recognises it by. */
data class Pc(
    val credentials: Credentials,
    val name: String = "",
    /** Where it last answered over Wi-Fi, for networks that block discovery. */
    val address: HostAddress? = null,
    /** When it was last connected, in milliseconds since 1970; 0 if never. */
    val lastUsed: Long = 0,
    /** Only read to select a PC after the update from versions that knew no selected one. */
    val auto: Boolean = true,
) {
    val keyId: String get() = credentials.keyId
    val hostId: String? get() = credentials.hostId
}

/** The list of paired PCs as plain data; [PcStore] keeps it on the device. */
object PcBook {
    /** Adds a newly paired PC. An older pairing with the same PC is replaced, others stay. */
    fun add(pcs: List<Pc>, new: Pc): List<Pc> {
        val old = pcs.firstOrNull { samePc(it.credentials, new.credentials) }
        val kept = new.copy(name = new.name.ifEmpty { old?.name.orEmpty() }, address = new.address ?: old?.address, auto = old?.auto ?: true)
        return pcs.filter { it !== old && it.keyId != new.keyId } + kept
    }

    /**
     * The selected PC after [new] was added to [before]. Pairing with a code selects it
     * ([chosen]); over USB the PC started it, so it may only fill an empty place.
     */
    fun selectedAfter(before: List<Pc>, selected: String?, new: Pc, chosen: Boolean): String {
        val current = before.firstOrNull { it.keyId == selected } ?: return new.keyId
        return if (chosen || samePc(current.credentials, new.credentials)) new.keyId else current.keyId
    }

    /** For versions that connected to any PC by themselves: the one used last, or the newest. */
    fun firstSelected(pcs: List<Pc>): String? = pcs.filter { it.auto }.sortedBy { it.lastUsed }.lastOrNull()?.keyId

    /** The key that a new pairing with the PC [hostId] makes useless. */
    fun replacedBy(pcs: List<Pc>, hostId: String): String? = pcs.firstOrNull { it.hostId == hostId }?.keyId

    /** Notes a session with a PC, and what it said about itself. */
    fun used(pcs: List<Pc>, keyId: String, hostId: String?, name: String?, address: HostAddress?, now: Long): List<Pc> = pcs.map { pc ->
        if (pc.keyId != keyId) return@map pc
        val creds = pc.credentials
        pc.copy(
            // A PC paired over USB by an older version did not say which one it was.
            credentials = if (creds.hostId == null && hostId != null) Credentials(creds.keyId, creds.key, creds.fingerprint, hostId) else creds,
            name = name ?: pc.name, address = address ?: pc.address, lastUsed = now,
        )
    }

    /** Without an ID there is no telling PCs apart, as in versions that knew only one. */
    private fun samePc(a: Credentials, b: Credentials) = a.hostId == b.hostId

    fun toJson(pcs: List<Pc>): String = JSONArray(
        pcs.map { pc ->
            JSONObject().put("key_id", pc.keyId).put("key", encode(pc.credentials.key))
                .putOpt("host_fp", pc.credentials.fingerprint?.let(::encode)).putOpt("host_id", pc.hostId)
                .put("name", pc.name).putOpt("address", pc.address?.toString()).put("last_used", pc.lastUsed)
                .put("auto", pc.auto)
        },
    ).toString()

    /** Skips entries it cannot read instead of losing the others. */
    fun fromJson(text: String): List<Pc> {
        val array = runCatching { JSONArray(text) }.getOrNull() ?: return emptyList()
        return (0 until array.length()).mapNotNull { i ->
            runCatching {
                val o = array.getJSONObject(i)
                val fingerprint = o.optString("host_fp").ifEmpty { null }?.let(::decode)
                val creds = Credentials(
                    o.getString("key_id"), decode(o.getString("key")), fingerprint,
                    o.optString("host_id").ifEmpty { null } ?: fingerprint?.let(Credentials::hostIdOf),
                )
                Pc(
                    creds, o.optString("name"), o.optString("address").ifEmpty { null }?.let(HostAddress::parse),
                    o.optLong("last_used"), o.optBoolean("auto", true),
                )
            }.getOrNull()
        }
    }

    private fun encode(bytes: ByteArray) = Base64.getEncoder().encodeToString(bytes)
    private fun decode(text: String) = Base64.getDecoder().decode(text)
}
