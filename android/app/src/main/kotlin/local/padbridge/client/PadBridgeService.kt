package local.padbridge.client

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.content.res.Configuration
import android.graphics.Point
import android.hardware.display.DisplayManager
import android.media.projection.MediaProjectionManager
import android.view.Display
import android.os.Binder
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import java.util.concurrent.CopyOnWriteArraySet
import java.util.concurrent.atomic.AtomicReference
import local.padbridge.client.audio.AudioPlayer
import local.padbridge.client.mirror.MirrorQuality
import local.padbridge.client.mirror.MirrorSession
import local.padbridge.client.protocol.MirrorStatus
import local.padbridge.client.protocol.Attempt
import local.padbridge.client.protocol.ClientHandshake
import local.padbridge.client.protocol.ConnectionState
import local.padbridge.client.protocol.Credentials
import local.padbridge.client.protocol.HostAddress
import local.padbridge.client.protocol.HostConnection
import local.padbridge.client.protocol.Pairing
import local.padbridge.client.protocol.PairingState
import local.padbridge.client.protocol.LanRoute
import local.padbridge.client.protocol.UsbRoute
import local.padbridge.client.video.DecoderStats
import local.padbridge.client.video.VideoDecoder
import org.json.JSONObject

/**
 * Keeps the connection to the PC alive while PadBridge is not on screen: PC audio keeps
 * playing, and the tablet can mirror its own screen while you use other apps. The activity
 * binds to it for video, state, and input. It runs until "Disconnect" in its notification.
 */
class PadBridgeService : Service() {
    interface Listener {
        fun onState(state: ConnectionState) = Unit
        fun onStats(stats: DecoderStats) = Unit
        /** PCs announcing PadBridge on this network, while looking for one. */
        fun onPcsFound(pcs: List<FoundPc>) = Unit
        /** This device joined or left a local network. */
        fun onNetwork(connected: Boolean) = Unit
        fun onPairing(state: PairingState) = Unit
        /** A PC asks to pair with this device; null once it stopped asking. */
        fun onPairAsk(ask: PcAsk?) = Unit
        /** The user chose Disconnect: the activity should close. */
        fun onDisconnect() = Unit
    }

    inner class LocalBinder : Binder() {
        val service: PadBridgeService get() = this@PadBridgeService
    }

    private val binder = LocalBinder()
    private val main = Handler(Looper.getMainLooper())
    private val listeners = CopyOnWriteArraySet<Listener>()
    lateinit var connection: HostConnection
        private set
    lateinit var decoder: VideoDecoder
        private set
    private val speaker = AudioPlayer()
    private lateinit var store: PcStore
    lateinit var identity: DeviceIdentity
        private set
    private lateinit var network: LocalNetwork
    private lateinit var announcer: AppAnnouncer
    /** Looks for requests from PCs, only while the app is on screen. */
    private lateinit var asks: NsdSearch<PcAsk>
    private val refusedPcs = mutableSetOf<String>()
    var pairAsk: PcAsk? = null
        private set
    lateinit var finder: PcFinder
        private set
    /** Latest geometry message from the activity (PROTOCOL.md §6); kept while it is away. */
    val geometry = AtomicReference<JSONObject?>(null)
    var state: ConnectionState = ConnectionState.Connecting
        private set
    var stats: DecoderStats? = null
        private set
    private var shownStatus = ""
    private var pairing: Pairing? = null
    /** The app shows the list of PCs, so look for them even while connected. */
    private var choosingPc = false
    var pairingState: PairingState? = null
        private set
    /** The running mirror of this tablet's screen to a PC display (PROTOCOL.md §7.5). */
    var mirror: MirrorSession? = null
        private set
    var mirrorDisplayName = ""
        private set
    var mirrorQuality = MirrorQuality.BALANCED
        private set
    /** The mirror_state object current when this mirror began; only newer ones count. */
    private var mirrorBaseline: MirrorStatus? = null
    val prefs by lazy { getSharedPreferences("mirror", MODE_PRIVATE) }

    override fun onCreate() {
        super.onCreate()
        createChannel(this)
        startForeground(NOTIFICATION_ID, notification(getString(R.string.status_connecting)), ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE)
        store = PcStore(this)
        identity = DeviceIdentity(this)
        network = LocalNetwork(
            this,
            onAvailable = {
                announcer.restart()
                if (listeners.isNotEmpty()) {
                    asks.stop()
                    asks.start()
                }
                if (state !is ConnectionState.Connected) {
                    finder.stop() // a search does not follow a change of network
                    finder.start()
                }
                connection.retryNow()
                listeners.forEach { it.onNetwork(true) }
            },
            onLost = {
                connection.networkLost()
                listeners.forEach { it.onNetwork(false) }
            },
        )
        announcer = AppAnnouncer(this, identity)
        finder = PcFinder(this, ::onFound)
        asks = NsdSearch(this, "_padbridge-ask._tcp", { PcAsk.from(identity.id, it.hostAddress(), it::text) }, ::onAsks)
        decoder = VideoDecoder(
            requestKeyframe = { connection.requestKeyframe() },
            onStats = { s -> main.post { stats = s; listeners.forEach { it.onStats(s) } } },
        )
        connection = HostConnection(
            attempts = ::attempts,
            handshake = { creds ->
                ClientHandshake(creds.keyId, creds.key, CAPABILITIES, BuildConfig.VERSION_NAME, identity.describe())
            },
            listener = { s -> main.post { onState(s) } },
            idle = { listeners.isEmpty() },
            geometry = { geometry.get() },
            onHostDisconnect = { paused = true },
            video = decoder,
            audio = speaker,
            onMirrorKeyframeRequest = { mirror?.requestKeyframe() },
        )
        connection.start()
        network.start()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_DISCONNECT -> {
                mirror?.stop("disconnected on the tablet")
                listeners.forEach { it.onDisconnect() }
                connection.stop()
                stopSelf()
            }
            ACTION_STOP_MIRROR -> mirror?.stop("stopped on the tablet")
        }
        return START_NOT_STICKY
    }

    override fun onBind(intent: Intent): IBinder = binder

    override fun onDestroy() {
        mirror?.stop("PadBridge closed")
        connection.stop()
        network.stop()
        announcer.stop()
        asks.stop()
        finder.stop()
        decoder.close()
        speaker.close()
        super.onDestroy()
    }

    /**
     * Starts mirroring after the user agreed in Android's screen-capture dialog. Android 14
     * requires the mediaProjection foreground type before the projection is created.
     */
    fun startMirror(resultCode: Int, consent: Intent, display: String, displayName: String, quality: MirrorQuality) {
        mirror?.stop("replaced")
        startForeground(
            NOTIFICATION_ID, notification(getString(R.string.status_mirroring, displayName), mirroring = true),
            ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE or ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION,
        )
        val projection = getSystemService(MediaProjectionManager::class.java).getMediaProjection(resultCode, consent)
        if (projection == null) {
            backToConnected()
            return
        }
        prefs.edit().putString("display", display).putString("quality", quality.name).apply()
        mirrorBaseline = (state as? ConnectionState.Connected)?.mirror
        mirrorDisplayName = displayName
        mirrorQuality = quality
        lateinit var session: MirrorSession
        session = MirrorSession(
            projection, display, quality, resources.displayMetrics.densityDpi,
            control = connection::mirrorControl,
            sink = connection::mirrorUnit,
            onEnded = { main.post { onMirrorEnded(session) } },
        )
        mirror = session
        val (w, h) = screenSize()
        session.start(w, h)
        listeners.forEach { it.onState(state) }
    }

    /** Look for PCs to pair with (true), or stop and forget the pairing attempt (false). */
    fun choosePc(on: Boolean) {
        choosingPc = on
        if (on) {
            finder.start()
        } else {
            pairing?.cancel()
            pairing = null
            pairingState = null
            if (state is ConnectionState.Connected) finder.stop()
        }
    }

    fun pairWith(address: HostAddress) {
        pairing?.cancel()
        lateinit var attempt: Pairing
        attempt = Pairing(
            address, identity.describe(), replaces = { PcBook.replacedBy(store.load(), Credentials.hostIdOf(it)) }, newSocket = network::socket,
            onPaired = { creds, name ->
                store.add(Pc(creds, name, address, System.currentTimeMillis())).also { saved ->
                    if (saved) main.post { connectTo(creds.keyId) }
                }
            },
            onState = { s ->
                main.post {
                    if (pairing === attempt) {
                        pairingState = s
                        listeners.forEach { it.onPairing(s) }
                    }
                }
            },
        )
        pairing = attempt
        attempt.start()
    }

    fun answerCode(same: Boolean) {
        pairing?.answer(same)
    }

    fun stopMirror() {
        mirror?.stop("stopped on the tablet")
    }

    private fun onMirrorEnded(session: MirrorSession) {
        if (mirror !== session) return
        mirror = null
        updateWifiLock()
        backToConnected()
        listeners.forEach { it.onState(state) }
    }

    private fun backToConnected() {
        shownStatus = statusLine(state)
        startForeground(NOTIFICATION_ID, notification(shownStatus), ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE)
    }

    /** The whole screen in its current orientation, in pixels. */
    private fun screenSize(): Pair<Int, Int> {
        val display = getSystemService(DisplayManager::class.java).getDisplay(Display.DEFAULT_DISPLAY)
        val size = Point()
        @Suppress("DEPRECATION")
        display.getRealSize(size)
        return size.x to size.y
    }

    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        mirror?.let { val (w, h) = screenSize(); it.resize(w, h) }
    }

    /** Fast Wi-Fi costs battery: only while connected over it with the app or a mirror on screen. */
    private fun updateWifiLock() {
        val wireless = (state as? ConnectionState.Connected)?.wireless == true
        network.keepFast(wireless && (listeners.isNotEmpty() || mirror != null))
    }

    fun addListener(listener: Listener) {
        listeners += listener
        asks.start()
        updateWifiLock()
        connection.retryNow()
        listener.onState(state)
        stats?.let(listener::onStats)
    }

    fun removeListener(listener: Listener) {
        listeners -= listener
        updateWifiLock()
        if (listeners.isEmpty()) asks.stop()
        // Nothing to keep alive in the background; reopening the app starts connecting again.
        if (paused && listeners.isEmpty()) stopSelf()
    }

    /** The PC the user chose, until something connects; and whether they disconnected. */
    @Volatile var chosen: String? = null
        private set
    @Volatile private var paused = false

    private fun attempts(): List<Attempt>? {
        val pcs = store.load().ifEmpty { return null }
        return ConnectPlan.steps(pcs, finder.found, chosen, paused).map { step ->
            val route = step.address?.let { LanRoute(it, step.pcs.single().credentials.fingerprint!!, network::socket) } ?: UsbRoute()
            Attempt(route, step.pcs.map { it.credentials })
        }
    }

    fun pcs(): List<Pc> = store.load()

    val onNetwork: Boolean get() = network.connected

    /** PCs see the new name at once if they are searching, else with the next connection. */
    fun rename(name: String) {
        identity.name = name
        announcer.restart()
    }

    /** Connect to this PC now, leaving another one if needed. */
    fun connectTo(keyId: String) {
        if ((state as? ConnectionState.Connected)?.session?.keyId == keyId) return
        chosen = keyId
        paused = false
        connection.replan()
    }

    /** Stay disconnected until the user connects again or reopens the app. */
    fun disconnect() {
        mirror?.stop("disconnected on the tablet")
        chosen = null
        paused = true
        connection.replan()
    }

    fun setAuto(keyId: String, on: Boolean) {
        store.setAuto(keyId, on)
        connection.retryNow()
    }

    fun forget(keyId: String) {
        store.forget(keyId)
        if (chosen == keyId) chosen = null
        if ((state as? ConnectionState.Connected)?.session?.keyId == keyId) connection.replan() else connection.retryNow()
    }

    private fun onAsks(found: List<PcAsk>) {
        val connected = state is ConnectionState.Connected
        found.firstNotNullOfOrNull { PcAsk.pcToConnect(it, store.load(), connected) }?.let { connectTo(it.keyId) }
        val ask = found.firstOrNull { it.action == PcAsk.PAIR && it.hostId !in refusedPcs }
        if (ask == pairAsk) return
        pairAsk = ask
        listeners.forEach { it.onPairAsk(ask) }
    }

    /** The user's answer to [pairAsk]. A refused PC is not shown again until the app restarts. */
    fun answerAsk(pair: Boolean) {
        val ask = pairAsk ?: return
        pairAsk = null
        listeners.forEach { it.onPairAsk(null) }
        if (pair) pairWith(ask.address) else refusedPcs += ask.hostId
    }

    /** A paired PC just appeared on the network: do not wait for the next attempt. */
    private fun onFound(pcs: List<FoundPc>) {
        if (state !is ConnectionState.Connected && store.load().any { pc -> pcs.any { it.id == pc.hostId } }) connection.retryNow()
        listeners.forEach { it.onPcsFound(pcs) }
    }

    private fun onState(newState: ConnectionState) {
        val before = state as? ConnectionState.Connected
        state = newState
        if (newState is ConnectionState.Connected) {
            if (!choosingPc) finder.stop()
            val session = newState.session
            if (before?.session?.sessionId != session.sessionId) {
                chosen = null // not on every update: a late one from the old PC must not undo a choice
                store.used(session.keyId, session.hostId, session.hostName, newState.address)
            }
        } else {
            finder.start()
        }
        updateWifiLock()
        mirror?.let { session ->
            val connected = newState as? ConnectionState.Connected
            val host = connected?.mirror
            when {
                connected == null -> session.stop("the PC disconnected")
                host !== mirrorBaseline && host != null && host.ended ->
                    session.stop(host.detail.ifEmpty { "the PC stopped showing the mirror" })
            }
        }
        listeners.forEach { it.onState(newState) }
        if (mirror != null) return // the notification says "Mirroring to …"
        val status = statusLine(newState)
        if (status != shownStatus) {
            shownStatus = status
            getSystemService(NotificationManager::class.java).notify(NOTIFICATION_ID, notification(status))
        }
    }

    private fun statusLine(state: ConnectionState): String = when (state) {
        is ConnectionState.Connected -> getString(R.string.status_connected)
        ConnectionState.Idle -> getString(R.string.status_disconnected)
        ConnectionState.NotPaired, is ConnectionState.AuthFailed -> getString(R.string.status_not_paired)
        else -> getString(R.string.status_connecting)
    }

    private fun notification(text: String, mirroring: Boolean = false): Notification {
        val open = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        val disconnect = PendingIntent.getService(
            this, 1, Intent(this, PadBridgeService::class.java).setAction(ACTION_DISCONNECT), PendingIntent.FLAG_IMMUTABLE,
        )
        val stopMirror = PendingIntent.getService(
            this, 2, Intent(this, PadBridgeService::class.java).setAction(ACTION_STOP_MIRROR), PendingIntent.FLAG_IMMUTABLE,
        )
        val builder = Notification.Builder(this, CHANNEL_ID)
            .setSmallIcon(android.R.drawable.stat_sys_data_bluetooth)
            .setContentTitle(getString(R.string.app_name))
            .setContentText(text)
            .setContentIntent(open)
            .setOngoing(true)
            .setForegroundServiceBehavior(Notification.FOREGROUND_SERVICE_IMMEDIATE)
        if (mirroring) {
            builder.addAction(Notification.Action.Builder(null, getString(R.string.action_stop_mirror), stopMirror).build())
        }
        return builder
            .addAction(Notification.Action.Builder(null, getString(R.string.action_disconnect), disconnect).build())
            .build()
    }

    companion object {
        val CAPABILITIES = listOf(
            "video.h264", "input.touch", "input.pointer", "input.keyboard", "input.text", "audio.output", "control.volume",
            "video.mirror", "audio.outputs", "control.open_url", "display.second_screen", "audio.tablet_capture",
        )
        const val ACTION_DISCONNECT = "local.padbridge.client.DISCONNECT"
        const val ACTION_STOP_MIRROR = "local.padbridge.client.STOP_MIRROR"
        private const val CHANNEL_ID = "connection"
        private const val NOTIFICATION_ID = 1

        private fun createChannel(context: Context) {
            val channel = NotificationChannel(CHANNEL_ID, context.getString(R.string.channel_connection), NotificationManager.IMPORTANCE_LOW)
            context.getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
        }
    }
}
