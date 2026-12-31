package local.padbridge.client

import android.content.Context
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import android.util.Log
import local.padbridge.client.protocol.ProtocolVersion

/**
 * Lets PCs on this network list the app while it runs (PROTOCOL.md §1.2). It only says that
 * the app is here: nothing listens, because this device always makes the connection.
 * Main thread only.
 */
class AppAnnouncer(context: Context, private val identity: DeviceIdentity) {
    private val nsd = context.getSystemService(NsdManager::class.java)
    private var registration: NsdManager.RegistrationListener? = null

    fun start() {
        if (registration != null || nsd == null) return
        val info = NsdServiceInfo().apply {
            serviceName = label(identity.name)
            serviceType = SERVICE_TYPE
            port = NO_PORT
            setAttribute("v", ProtocolVersion.STRING)
            setAttribute("id", identity.id)
        }
        registration = object : NsdManager.RegistrationListener {
            override fun onServiceRegistered(info: NsdServiceInfo) = Unit
            override fun onServiceUnregistered(info: NsdServiceInfo) = Unit
            override fun onUnregistrationFailed(info: NsdServiceInfo, error: Int) = Unit
            override fun onRegistrationFailed(info: NsdServiceInfo, error: Int) {
                Log.w("PadBridge", "not announced: $error") // PCs cannot list it; all else works
            }
        }.also { nsd.registerService(info, NsdManager.PROTOCOL_DNS_SD, it) }
    }

    fun stop() {
        val old = registration ?: return
        registration = null
        try {
            nsd?.unregisterService(old)
        } catch (e: IllegalArgumentException) {
            // It never started.
        }
    }

    /** After the name or the network changed. */
    fun restart() {
        stop()
        start()
    }

    companion object {
        private const val SERVICE_TYPE = "_padbridge-app._tcp"
        private const val NO_PORT = 9 // "discard": Android insists on a port, and none is open
        private const val MAX_LABEL_BYTES = 63

        /** DNS-SD names hold 63 bytes, not characters; never cut one in the middle. */
        fun label(name: String): String {
            val out = StringBuilder()
            var size = 0
            for (point in name.codePoints()) {
                val char = String(Character.toChars(point))
                size += char.toByteArray().size
                if (size > MAX_LABEL_BYTES) break
                out.append(char)
            }
            return out.toString().trim().ifEmpty { "Android" }
        }
    }
}
