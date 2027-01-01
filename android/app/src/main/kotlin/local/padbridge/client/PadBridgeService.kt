package local.padbridge.client

import local.padbridge.client.camera.CameraSession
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
import android.os.SystemClock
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
        /** The search for PCs started, ended, or found something: see [search]. */
        fun onSearch() = Unit
        /** This device joined or left a local network. */
        fun onNetwork(connected: Boolean) = Unit
        fun onPairing(state: PairingState) = Unit
        /** A PC asks to pair with this device or to be used; null once it stopped asking. */
        fun onAsk(ask: PcAsk?) = Unit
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
    /** Looks for requests from PCs, only while one could be answered (see [updateAsks]). */
    private lateinit var asks: NsdSearch<PcAsk>
    private val refusedAsks = mutableSetOf<String>()
    var ask: PcAsk? = null
        private set
    private lateinit var finder: PcFinder
    /** Decides when [finder] runs. */
    lateinit var search: PcSearch
        private set
    /** Latest geometry message from the activity (PROTOCOL.md §6); kept while it is away. */
    val geometry = AtomicReference<JSONObject?>(null)
    var state: ConnectionState = ConnectionState.Connecting
        private set
    var stats: DecoderStats? = null
        private set
    private var shownStatus = ""
    private var pairing: Pairing? = null
    /** The app shows the list of PCs: there, another one may ask even while connected. */
    private var choosingPc = false
    var pairingState: PairingState? = null
        private set
    /** The camera while the PC uses it; the activity owns it, as it only runs while the app is on screen. */
    @Volatile var camera: CameraSession? = null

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
                asks.stop() // a search does not follow a change of network
                updateAsks()
                search.networkChanged(canLookUp())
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
        search = PcSearch(
            start = { finder.start() }, stop = { finder.stop() },
            later = { ms, call -> Runnable(call).let { main.postDelayed(it, ms); { main.removeCallbacks(it) } } },
            now = SystemClock::elapsedRealtime,
            onChange = { listeners.forEach { it.onSearch() } },
        )
        asks = NsdSearch(this, "_padbridge-ask._tcp", { PcAsk.from(identity.id, it.hostAddress(), it.serviceName, it::text) }, ::onAsks)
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
            onCameraKeyframeRequest = { camera?.requestKeyframe() },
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
        search.hide()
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

    /** The list of PCs is shown (true), or left (false), which ends its search and a pairing. */
    fun choosePc(on: Boolean) {
        choosingPc = on
        if (!on) {
            endPairing()
            search.leave()
        }
        updateAsks()
    }

    fun endPairing() {
        pairing?.cancel()
        pairing = null
        pairingState = null
    }

    /** Nobody can answer a PC while the app is away, and nobody has to while its PC is connected. */
    private fun updateAsks() {
        if (listeners.isNotEmpty() && (state !is ConnectionState.Connected || choosingPc)) {
            asks.start()
        } else {
            asks.stop()
            show(null)
        }
    }

    /** Whether the awaited PC may be looked for, in case it has another address now. */
    private fun canLookUp() = listeners.isNotEmpty() && network.connected && awaited?.credentials?.fingerprint != null

    fun pairWith(address: HostAddress) {
        search.finish()
        pairing?.cancel()
        lateinit var attempt: Pairing
        attempt = Pairing(
            address, identity.describe(), replaces = { PcBook.replacedBy(store.load(), Credentials.hostIdOf(it)) }, newSocket = network::socket,
            onPaired = { creds, name ->
                store.add(Pc(creds, name, address, System.currentTimeMillis()), chosen = true).also { saved ->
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
        updateAsks()
        updateWifiLock()
        connection.retryNow()
        listener.onState(state)
        stats?.let(listener::onStats)
    }

    fun removeListener(listener: Listener) {
        listeners -= listener
        updateWifiLock()
        updateAsks()
        if (listeners.isEmpty()) search.hide()
        // Nothing to keep alive in the background; reopening the app starts connecting again.
        if (paused && listeners.isEmpty()) stopSelf()
    }

    /** The user disconnected: the selected PC stays selected, but is not connected to. */
    @Volatile private var paused = false

    /** The selected PC; null if the user has to choose one. */
    val selected: Pc? get() = store.selected()?.let { key -> store.load().firstOrNull { it.keyId == key } }

    /** The PC to connect to as soon as it answers; null if none, or while disconnected by the user. */
    val awaited: Pc? get() = if (paused || state is ConnectionState.Connected) null else selected

    private fun attempts(): List<Attempt>? {
        val pcs = store.load().ifEmpty { return null }
        return ConnectPlan.steps(pcs, finder.found, store.selected(), paused).map { step ->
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

    /** Selects this PC and connects to it now, leaving another one if needed. */
    fun connectTo(keyId: String) {
        store.select(keyId)
        search.finish()
        search.settled()
        if ((state as? ConnectionState.Connected)?.session?.keyId == keyId) return
        paused = false
        connection.replan()
    }

    /** Stay disconnected until the user connects again or reopens the app. */
    fun disconnect() {
        mirror?.stop("disconnected on the tablet")
        paused = true
        connection.replan()
    }

    fun forget(keyId: String) {
        store.forget(keyId)
        if ((state as? ConnectionState.Connected)?.session?.keyId == keyId) connection.replan() else connection.retryNow()
    }

    private fun onAsks(found: List<PcAsk>) {
        val connected = state is ConnectionState.Connected
        found.firstNotNullOfOrNull { PcAsk.pcToConnect(it, store.load(), store.selected(), connected) }?.let { connectTo(it.keyId) }
        show(PcAsk.question(found, store.load(), store.selected(), refusedAsks))
    }

    private fun show(next: PcAsk?) {
        if (next == ask) return
        ask = next
        listeners.forEach { it.onAsk(next) }
    }

    /** The user's answer to [ask]. A PC refused for pairing is not shown again until the app restarts. */
    fun answerAsk(yes: Boolean) {
        val answered = ask ?: return
        show(null)
        when {
            !yes -> refusedAsks += answered.refusal
            answered.action == PcAsk.PAIR -> pairWith(answered.address)
            else -> store.load().firstOrNull { it.hostId == answered.hostId }?.let { connectTo(it.keyId) }
        }
    }

    /** The awaited PC just appeared on the network: do not wait for the next attempt. */
    private fun onFound(pcs: List<FoundPc>) {
        val wanted = awaited
        val seen = wanted != null && pcs.any { it.id == wanted.hostId }
        if (seen) connection.retryNow()
        search.found(pcs, seen)
        listeners.forEach { it.onSearch() }
    }

    private fun onState(newState: ConnectionState) {
        val before = state as? ConnectionState.Connected
        state = newState
        if (newState is ConnectionState.Connected) {
            search.settled()
            val session = newState.session
            if (before?.session?.sessionId != session.sessionId) {
                store.used(session.keyId, session.hostId, session.hostName, newState.address)
            }
        } else if (newState is ConnectionState.Disconnected && before == null) { // not the end of a session
            search.failed(canLookUp())
        }
        updateAsks()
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
        else -> awaited?.name?.ifEmpty { null }?.let { getString(R.string.status_waiting_for, it) } ?: getString(R.string.status_connecting)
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
            "video.mirror", "audio.outputs", "control.open_url", "display.second_screen", "audio.tablet_capture", "input.text_focus",
            "video.camera",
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
