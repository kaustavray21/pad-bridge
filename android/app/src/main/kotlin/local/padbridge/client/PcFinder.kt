package local.padbridge.client

import android.content.Context
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import android.net.wifi.WifiManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.util.Log
import java.net.Inet4Address
import local.padbridge.client.protocol.HostAddress

/** A PC announcing PadBridge on this network. [id] is a hint, never proof (PROTOCOL.md §1.1). */
data class FoundPc(val name: String, val id: String, val address: HostAddress)

/** Finds PCs with DNS-SD while started. Main thread only, except [found]. */
class PcFinder(context: Context, private val onChange: (List<FoundPc>) -> Unit) {
    private val nsd = context.getSystemService(NsdManager::class.java)
    // Some devices drop multicast, and with it every announcement, unless an app asks for it.
    private val multicast = context.applicationContext.getSystemService(WifiManager::class.java)
        ?.createMulticastLock("padbridge-discovery")?.apply { setReferenceCounted(false) }
    private val main = Handler(Looper.getMainLooper())
    private var search: Search? = null

    @Volatile var found: List<FoundPc> = emptyList()
        private set

    fun start() {
        if (search != null || nsd == null) return
        multicast?.acquire()
        search = Search().also { nsd.discoverServices(SERVICE_TYPE, NsdManager.PROTOCOL_DNS_SD, it) }
    }

    fun stop() {
        val old = search ?: return
        search = null
        multicast?.release()
        try {
            nsd?.stopServiceDiscovery(old)
        } catch (e: IllegalArgumentException) {
            // It never started.
        }
    }

    private fun update(pcs: List<FoundPc>) {
        if (pcs == found) return
        found = pcs
        onChange(pcs)
    }

    /** One discovery run. Android resolves one service at a time, so they queue up. */
    private inner class Search : NsdManager.DiscoveryListener {
        private val queue = ArrayDeque<NsdServiceInfo>()
        private var resolving = false

        private fun post(block: () -> Unit) = main.post { if (search === this) block() }

        override fun onDiscoveryStarted(type: String) = post { update(emptyList()) }.let {}

        override fun onServiceFound(info: NsdServiceInfo) = post {
            queue += info
            resolveNext()
        }.let {}

        override fun onServiceLost(info: NsdServiceInfo) = post {
            update(found.filter { it.name != info.serviceName })
        }.let {}

        override fun onStartDiscoveryFailed(type: String, error: Int) = post {
            Log.w(TAG, "discovery failed: $error")
            search = null
            multicast?.release()
        }.let {}

        override fun onStopDiscoveryFailed(type: String, error: Int) = Unit

        override fun onDiscoveryStopped(type: String) = Unit

        private fun resolveNext() {
            if (resolving) return
            val next = queue.removeFirstOrNull() ?: return
            resolving = true
            @Suppress("DEPRECATION") // its replacement needs Android 14
            nsd.resolveService(next, object : NsdManager.ResolveListener {
                override fun onServiceResolved(info: NsdServiceInfo) = done(toPc(info))

                override fun onResolveFailed(info: NsdServiceInfo, error: Int) = done(null)
            })
        }

        private fun done(pc: FoundPc?) = post {
            resolving = false
            if (pc != null) update(found.filter { it.name != pc.name } + pc)
            resolveNext()
        }.let {}
    }

    private fun toPc(info: NsdServiceInfo): FoundPc? {
        @Suppress("DEPRECATION")
        val addresses = if (Build.VERSION.SDK_INT >= 34) info.hostAddresses else listOfNotNull(info.host)
        val ip = addresses.firstOrNull { it is Inet4Address }?.hostAddress ?: return null
        val id = info.attributes["id"]?.toString(Charsets.US_ASCII).orEmpty()
        return FoundPc(info.serviceName, id, HostAddress(ip, info.port))
    }

    companion object {
        private const val TAG = "PadBridge"
        private const val SERVICE_TYPE = "_padbridge._tcp"

        fun idOf(fingerprint: ByteArray): String = fingerprint.take(8).joinToString("") { "%02x".format(it) }

        /** Where to look for the paired PC: where it announces itself, then where it last was. */
        fun candidates(fingerprint: ByteArray, found: List<FoundPc>, last: HostAddress?): List<HostAddress> {
            val id = idOf(fingerprint)
            return (found.filter { it.id == id }.map { it.address } + listOfNotNull(last)).distinct()
        }
    }
}
