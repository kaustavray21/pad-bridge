package local.padbridge.client

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.net.wifi.WifiManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import java.net.Socket

/** Follows the Wi-Fi (or Ethernet) network the PC is on. Callbacks come on the main thread. */
class LocalNetwork(context: Context, private val onAvailable: () -> Unit, private val onLost: () -> Unit) {
    private val connectivity = context.getSystemService(ConnectivityManager::class.java)

    @Suppress("DEPRECATION") // the low-latency mode needs Android 10
    private val lock = context.applicationContext.getSystemService(WifiManager::class.java)?.createWifiLock(
        if (Build.VERSION.SDK_INT >= 29) WifiManager.WIFI_MODE_FULL_LOW_LATENCY else WifiManager.WIFI_MODE_FULL_HIGH_PERF,
        "padbridge-stream",
    )?.apply { setReferenceCounted(false) }

    @Volatile private var network: Network? = null
    val connected: Boolean get() = network != null

    private val callback = object : ConnectivityManager.NetworkCallback() {
        override fun onAvailable(network: Network) {
            this@LocalNetwork.network = network
            onAvailable.invoke()
        }

        override fun onLost(network: Network) {
            if (this@LocalNetwork.network != network) return
            this@LocalNetwork.network = null
            onLost.invoke()
        }
    }

    fun start() {
        val request = NetworkRequest.Builder() // without the default "has internet" requirement
            .removeCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
            .addTransportType(NetworkCapabilities.TRANSPORT_WIFI)
            .addTransportType(NetworkCapabilities.TRANSPORT_ETHERNET)
            .build()
        connectivity.registerNetworkCallback(request, callback, Handler(Looper.getMainLooper()))
    }

    fun stop() {
        connectivity.unregisterNetworkCallback(callback)
        keepFast(false)
    }

    /**
     * A socket on this network. A phone on Wi-Fi without internet would otherwise send even
     * local traffic over mobile data.
     */
    fun socket(): Socket = network?.socketFactory?.createSocket() ?: Socket()

    /** Keep Wi-Fi out of power saving, which delays frames, while a picture is streaming. */
    fun keepFast(on: Boolean) {
        val lock = lock ?: return
        if (on && !lock.isHeld) lock.acquire() else if (!on && lock.isHeld) lock.release()
    }
}
