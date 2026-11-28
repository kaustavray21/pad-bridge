package local.padbridge.client

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Binder
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import java.util.concurrent.CopyOnWriteArraySet
import java.util.concurrent.atomic.AtomicReference
import local.padbridge.client.audio.AudioPlayer
import local.padbridge.client.protocol.ClientHandshake
import local.padbridge.client.protocol.ConnectionState
import local.padbridge.client.protocol.HostConnection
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
    /** Latest geometry message from the activity (PROTOCOL.md §6); kept while it is away. */
    val geometry = AtomicReference<JSONObject?>(null)
    var state: ConnectionState = ConnectionState.Connecting
        private set
    var stats: DecoderStats? = null
        private set
    private var shownStatus = ""

    override fun onCreate() {
        super.onCreate()
        createChannel(this)
        startForeground(NOTIFICATION_ID, notification(getString(R.string.status_connecting)), ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE)
        val store = PairingStore(this)
        decoder = VideoDecoder(
            requestKeyframe = { connection.requestKeyframe() },
            onStats = { s -> main.post { stats = s; listeners.forEach { it.onStats(s) } } },
        )
        connection = HostConnection(
            credentials = store::load,
            handshake = { creds ->
                ClientHandshake(creds.keyId, creds.key, CAPABILITIES, BuildConfig.VERSION_NAME, Build.MODEL, Build.VERSION.SDK_INT)
            },
            listener = { s -> main.post { onState(s) } },
            geometry = { geometry.get() },
            video = decoder,
            audio = speaker,
        )
        connection.start()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_DISCONNECT) {
            listeners.forEach { it.onDisconnect() }
            connection.stop()
            stopSelf()
        }
        return START_NOT_STICKY
    }

    override fun onBind(intent: Intent): IBinder = binder

    override fun onDestroy() {
        connection.stop()
        decoder.close()
        speaker.close()
        super.onDestroy()
    }

    fun addListener(listener: Listener) {
        listeners += listener
        listener.onState(state)
        stats?.let(listener::onStats)
    }

    fun removeListener(listener: Listener) {
        listeners -= listener
    }

    private fun onState(newState: ConnectionState) {
        state = newState
        listeners.forEach { it.onState(newState) }
        val status = statusLine(newState)
        if (status != shownStatus) {
            shownStatus = status
            getSystemService(NotificationManager::class.java).notify(NOTIFICATION_ID, notification(status))
        }
    }

    private fun statusLine(state: ConnectionState): String = when (state) {
        is ConnectionState.Connected -> getString(R.string.status_connected)
        ConnectionState.NotPaired, is ConnectionState.AuthFailed -> getString(R.string.status_not_paired)
        else -> getString(R.string.status_connecting)
    }

    private fun notification(text: String): Notification {
        val open = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        val disconnect = PendingIntent.getService(
            this, 1, Intent(this, PadBridgeService::class.java).setAction(ACTION_DISCONNECT), PendingIntent.FLAG_IMMUTABLE,
        )
        return Notification.Builder(this, CHANNEL_ID)
            .setSmallIcon(android.R.drawable.stat_sys_data_bluetooth)
            .setContentTitle(getString(R.string.app_name))
            .setContentText(text)
            .setContentIntent(open)
            .setOngoing(true)
            .setForegroundServiceBehavior(Notification.FOREGROUND_SERVICE_IMMEDIATE)
            .addAction(Notification.Action.Builder(null, getString(R.string.action_disconnect), disconnect).build())
            .build()
    }

    companion object {
        val CAPABILITIES = listOf(
            "video.h264", "input.touch", "input.pointer", "input.keyboard", "input.text", "audio.output", "control.volume",
        )
        const val ACTION_DISCONNECT = "local.padbridge.client.DISCONNECT"
        private const val CHANNEL_ID = "connection"
        private const val NOTIFICATION_ID = 1

        private fun createChannel(context: Context) {
            val channel = NotificationChannel(CHANNEL_ID, context.getString(R.string.channel_connection), NotificationManager.IMPORTANCE_LOW)
            context.getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
        }
    }
}
