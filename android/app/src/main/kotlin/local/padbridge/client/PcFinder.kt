package local.padbridge.client

import android.content.Context
import android.net.nsd.NsdServiceInfo
import android.os.Build
import java.net.Inet4Address
import local.padbridge.client.protocol.HostAddress

/** A PC announcing Konkatter on this network. [id] is a hint, never proof (PROTOCOL.md §1.1). */
data class FoundPc(val name: String, val id: String, val address: HostAddress)

/** Finds PCs with DNS-SD while started. Main thread only, except [found]. */
class PcFinder(context: Context, onChange: (List<FoundPc>) -> Unit) {
    private val search = NsdSearch(context, "_padbridge._tcp", ::toPc, onChange)
    val found: List<FoundPc> get() = search.found

    fun start() = search.start()

    fun stop() = search.stop()

    private fun toPc(info: NsdServiceInfo): FoundPc? {
        return FoundPc(info.serviceName, info.text("id"), info.hostAddress() ?: return null)
    }

    companion object {
        /** Where to look for a paired PC: where it announces itself, then where it last was. */
        fun candidates(hostId: String?, found: List<FoundPc>, last: HostAddress?): List<HostAddress> =
            (found.filter { it.id == hostId }.map { it.address } + listOfNotNull(last)).distinct()
    }
}

/** A TXT record; empty if absent. */
internal fun NsdServiceInfo.text(key: String): String = attributes[key]?.toString(Charsets.UTF_8).orEmpty()

internal fun NsdServiceInfo.hostAddress(): HostAddress? {
    @Suppress("DEPRECATION")
    val addresses = if (Build.VERSION.SDK_INT >= 34) hostAddresses else listOfNotNull(host)
    return addresses.firstOrNull { it is Inet4Address }?.hostAddress?.let { HostAddress(it, port) }
}
