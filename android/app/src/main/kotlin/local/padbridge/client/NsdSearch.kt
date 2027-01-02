package local.padbridge.client

import android.content.Context
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import android.net.wifi.WifiManager
import android.os.Handler
import android.os.Looper
import android.util.Log

/** Lists the services of one [type] on this network while started. Main thread only, except [found]. */
class NsdSearch<T : Any>(
    context: Context,
    private val type: String,
    private val read: (NsdServiceInfo) -> T?,
    private val onChange: (List<T>) -> Unit,
) {
    private val nsd = context.getSystemService(NsdManager::class.java)
    // Some devices drop multicast, and with it every announcement, unless an app asks for it.
    private val multicast = context.applicationContext.getSystemService(WifiManager::class.java)
        ?.createMulticastLock("padbridge-discovery")?.apply { setReferenceCounted(false) }
    private val main = Handler(Looper.getMainLooper())
    private var run: Run? = null
    private var byName: Map<String, T> = emptyMap()

    @Volatile var found: List<T> = emptyList()
        private set

    fun start() {
        if (run != null || nsd == null) return
        multicast?.acquire()
        run = Run().also { nsd.discoverServices(type, NsdManager.PROTOCOL_DNS_SD, it) }
    }

    fun stop() {
        val old = run ?: return
        run = null
        multicast?.release()
        try {
            nsd?.stopServiceDiscovery(old)
        } catch (e: IllegalArgumentException) {
            // It never started.
        }
    }

    private fun update(next: Map<String, T>) {
        byName = next
        val list = next.values.toList()
        if (list == found) return
        found = list
        onChange(list)
    }

    /** One discovery run; answers to an earlier one are ignored. */
    private inner class Run : NsdManager.DiscoveryListener {
        /** Announced now: a service may leave while it still waits to be resolved. */
        private val present = mutableSetOf<String>()

        private fun post(block: () -> Unit) {
            main.post { if (run === this) block() }
        }

        override fun onDiscoveryStarted(type: String) = post { update(emptyMap()) }

        override fun onServiceFound(info: NsdServiceInfo) = post {
            present += info.serviceName
            resolver.resolve(nsd!!, info) { resolved ->
                val item = resolved?.let(read)
                if (run === this && item != null && info.serviceName in present) update(byName + (info.serviceName to item))
            }
        }

        override fun onServiceLost(info: NsdServiceInfo) = post {
            present -= info.serviceName
            update(byName - info.serviceName)
        }

        override fun onStartDiscoveryFailed(type: String, error: Int) = post {
            Log.w("Konkatter", "discovery failed: $error")
            run = null
            multicast?.release()
        }

        override fun onStopDiscoveryFailed(type: String, error: Int) = Unit

        override fun onDiscoveryStopped(type: String) = Unit
    }

    /** Android resolves one service at a time, across all searches, so they queue up. */
    private class Resolver {
        private val main = Handler(Looper.getMainLooper())
        private val queue = ArrayDeque<Triple<NsdManager, NsdServiceInfo, (NsdServiceInfo?) -> Unit>>()
        private var busy = false

        fun resolve(nsd: NsdManager, info: NsdServiceInfo, done: (NsdServiceInfo?) -> Unit) {
            queue += Triple(nsd, info, done)
            next()
        }

        private fun next() {
            if (busy) return
            val (nsd, info, done) = queue.removeFirstOrNull() ?: return
            busy = true
            fun finish(result: NsdServiceInfo?) {
                main.post {
                    busy = false
                    done(result)
                    next()
                }
            }
            @Suppress("DEPRECATION") // its replacement needs Android 14
            nsd.resolveService(info, object : NsdManager.ResolveListener {
                override fun onServiceResolved(info: NsdServiceInfo) = finish(info)
                override fun onResolveFailed(info: NsdServiceInfo, error: Int) = finish(null)
            })
        }
    }

    private companion object {
        val resolver = Resolver()
    }
}
