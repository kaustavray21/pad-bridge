package local.padbridge.client.ui

import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.temporal.ChronoUnit
import java.util.Locale
import local.padbridge.client.FoundPc
import local.padbridge.client.Pc
import local.padbridge.client.SearchState
import local.padbridge.client.protocol.ConnectionState
import local.padbridge.client.protocol.HostAddress

enum class PcState { CONNECTED, CONNECTING, REJECTED, AVAILABLE, OFFLINE, NEW }

/** One line of the Devices page. [keyId] is null for a PC that was never paired. */
data class PcEntry(
    val state: PcState,
    val name: String,
    val detail: String,
    val keyId: String? = null,
    /** Where it announces itself now, or last answered if it has to be paired again. */
    val address: HostAddress? = null,
)

/**
 * Paired PCs, the most useful first, then the others found on this network.
 * [wanted] is the key of the selected PC while it has not answered yet.
 */
fun pcList(pcs: List<Pc>, found: List<FoundPc>, state: ConnectionState, wanted: String?, now: Long, zone: ZoneId): List<PcEntry> {
    val connected = state as? ConnectionState.Connected
    val paired = pcs.sortedByDescending { it.lastUsed }.map { pc ->
        val here = found.firstOrNull { it.id == pc.hostId }
        val rejected = state is ConnectionState.AuthFailed && state.keyId == pc.keyId
        val (shown, detail) = when {
            connected?.session?.keyId == pc.keyId -> PcState.CONNECTED to connectedDetail(connected)
            rejected -> PcState.REJECTED to "It does not accept this device any more. Pair again."
            wanted == pc.keyId -> PcState.CONNECTING to "Waiting for it to answer"
            here != null -> PcState.AVAILABLE to "Available"
            else -> PcState.OFFLINE to lastSeen(pc.lastUsed, now, zone)
        }
        PcEntry(shown, pc.name.ifEmpty { here?.name ?: "PC" }, detail, pc.keyId, here?.address ?: pc.address.takeIf { rejected })
    }
    val known = pcs.mapNotNull { it.hostId }.toSet()
    val new = found.filter { it.id !in known }.sortedBy { it.name.lowercase(Locale.ROOT) }
        .map { PcEntry(PcState.NEW, it.name, it.address.toString(), address = it.address) }
    return paired.sortedBy { it.state } + new
}

fun connectedDetail(state: ConnectionState.Connected): String =
    "Connected · " + (if (state.wireless) "Wi-Fi" else "USB") + (state.rttMs?.let { " · %.0f ms".format(Locale.ROOT, it) } ?: "")

fun lastSeen(at: Long, now: Long, zone: ZoneId): String {
    if (at <= 0) return "Not connected yet"
    val seen = Instant.ofEpochMilli(at).atZone(zone)
    val today: LocalDate = Instant.ofEpochMilli(now).atZone(zone).toLocalDate()
    val days = ChronoUnit.DAYS.between(seen.toLocalDate(), today)
    return when {
        days <= 0 -> "Last connected today at " + seen.format(DateTimeFormatter.ofPattern("HH:mm", Locale.ROOT))
        days == 1L -> "Last connected yesterday"
        days < 7 -> "Last connected $days days ago"
        else -> "Last connected on " + seen.format(DateTimeFormatter.ofPattern("d MMMM yyyy", Locale.ENGLISH))
    }
}

/** What the connection button says: the PC if there is one, else the state. */
fun connectionLabel(state: ConnectionState, waitingFor: String? = null): String = when (state) {
    is ConnectionState.Connected -> state.session.hostName ?: "Connected"
    ConnectionState.NotPaired -> "Pair a PC"
    is ConnectionState.AuthFailed -> "Pair again"
    ConnectionState.Connecting, is ConnectionState.Disconnected -> "Waiting for ${waitingFor ?: "the PC"}"
    ConnectionState.Idle -> "Not connected"
}

/** Title and advice while no new PC is listed. */
fun searchHint(wifi: Boolean, search: SearchState): Pair<String, String> = when {
    !wifi -> "No Wi-Fi" to "Connect this device to the PC's network, or plug in a USB cable."
    search == SearchState.IDLE -> "Looking for a new PC?" to "On the PC, open Konkatter and turn on Wireless in Settings. Then tap Search here."
    search == SearchState.SEARCHING -> "Searching…" to "This takes up to 30 seconds."
    else -> "No other PC found" to "On the PC, open Konkatter and turn on Wireless in Settings. Both must be on the same network; " +
        "guest and office Wi-Fi often keep devices apart."
}
