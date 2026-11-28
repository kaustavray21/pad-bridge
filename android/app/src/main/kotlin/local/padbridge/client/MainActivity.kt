package local.padbridge.client

import android.app.Activity
import android.content.ComponentName
import android.content.Intent
import android.content.ServiceConnection
import android.content.pm.PackageManager
import android.os.IBinder
import android.graphics.Color
import android.graphics.Typeface
import android.os.Build
import android.os.Bundle
import android.annotation.SuppressLint
import android.view.Gravity
import android.view.KeyEvent
import android.view.MotionEvent
import android.view.SurfaceHolder
import android.view.SurfaceView
import android.view.View
import android.view.WindowInsets
import android.view.WindowInsetsController
import android.view.WindowManager
import android.widget.FrameLayout
import android.widget.TextView
import java.util.Locale
import local.padbridge.client.mirror.MirrorQuality
import local.padbridge.client.protocol.ConnectionState
import local.padbridge.client.protocol.DisplayInfo
import local.padbridge.client.protocol.Geometry
import local.padbridge.client.protocol.HostStatus
import local.padbridge.client.protocol.Pointer
import local.padbridge.client.protocol.ProtocolVersion
import local.padbridge.client.protocol.TouchAction
import local.padbridge.client.protocol.TouchMapper
import local.padbridge.client.protocol.VolumeState
import local.padbridge.client.video.DecoderStats
import org.json.JSONObject

/**
 * Fullscreen video from the host with a status overlay. Rotation is handled in place
 * (configChanges in the manifest), so it only changes the geometry, not the connection.
 * The connection itself lives in [PadBridgeService], which outlives this activity.
 */
class MainActivity : Activity(), PadBridgeService.Listener, MenuPanel.Actions {
    private lateinit var root: FrameLayout
    private lateinit var surfaceView: SurfaceView
    private lateinit var overlay: TextView
    private lateinit var cover: View
    private lateinit var volumePanel: VolumePanel
    private lateinit var menuButton: TextView
    private lateinit var menu: MenuPanel
    /** Mirror the user chose, waiting for Android's screen-capture consent. */
    private var pendingMirror: Pair<DisplayInfo, MirrorQuality>? = null
    /** The PC volume as last shown: the host's, or the user's newer local change. */
    private var pcVolume: VolumeState? = null
    private var lastVolumeChange = 0L
    private var service: PadBridgeService? = null
    private var surface: android.view.Surface? = null
    private var latestGeometry: JSONObject? = null
    private val serviceConnection = object : ServiceConnection {
        override fun onServiceConnected(name: ComponentName, binder: IBinder) {
            val s = (binder as PadBridgeService.LocalBinder).service
            service = s
            latestGeometry?.let { s.geometry.set(it) }
            s.decoder.setSurface(surface)
            s.addListener(this@MainActivity)
        }

        override fun onServiceDisconnected(name: ComponentName) {
            service = null
        }
    }
    private var geometry: Geometry? = null
    private var geometryEpoch = 0L // from [nextGeometryEpoch]
    private val touchMapper = TouchMapper()
    private var state: ConnectionState = ConnectionState.Connecting
    private var stats: DecoderStats? = null
    private var shownStream: local.padbridge.client.protocol.StreamConfig? = null
    private var videoW = DEFAULT_W
    private var videoH = DEFAULT_H

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        // Volume keys change the PC's volume while connected (onKeyDown), else the tablet's.
        volumeControlStream = android.media.AudioManager.STREAM_MUSIC
        root = FrameLayout(this).apply { setBackgroundColor(Color.BLACK) }
        surfaceView = SurfaceView(this)
        overlay = TextView(this).apply {
            typeface = Typeface.MONOSPACE
            setTextColor(Color.LTGRAY)
            setShadowLayer(4f, 0f, 0f, Color.BLACK)
            val pad = (16 * resources.displayMetrics.density).toInt()
            setPadding(pad, pad, pad, pad)
        }
        // Covers the video whenever the picture may be stale (disconnected, or a new stream
        // that has not decoded its first frame yet); a SurfaceView keeps its last image.
        cover = View(this).apply { setBackgroundColor(Color.BLACK) }
        root.addView(surfaceView, FrameLayout.LayoutParams(1, 1))
        root.addView(cover, FrameLayout.LayoutParams(-1, -1))
        root.addView(overlay, FrameLayout.LayoutParams(-2, -2, Gravity.TOP or Gravity.START))
        volumePanel = VolumePanel(this, onLevel = { setPcVolume(level = it) }, onMuteToggle = {
            pcVolume?.let { setPcVolume(muted = !it.muted) }
        })
        val density = resources.displayMetrics.density
        root.addView(
            volumePanel,
            FrameLayout.LayoutParams((440 * density).toInt(), -2, Gravity.TOP or Gravity.CENTER_HORIZONTAL).apply {
                topMargin = (24 * density).toInt()
            },
        )
        // The menu button sits in the bottom-left corner, the least used part of a desktop;
        // touches on it and on the menu stay on the tablet.
        menuButton = TextView(this).apply {
            text = "☰"
            textSize = 20f
            gravity = Gravity.CENTER
            setTextColor(Color.WHITE)
            alpha = 0.55f
            background = android.graphics.drawable.GradientDrawable().apply {
                shape = android.graphics.drawable.GradientDrawable.OVAL
                setColor(0xAA202124.toInt())
            }
            contentDescription = "PadBridge menu"
            setOnClickListener { openMenu() }
        }
        root.addView(
            menuButton,
            FrameLayout.LayoutParams((44 * density).toInt(), (44 * density).toInt(), Gravity.BOTTOM or Gravity.START).apply {
                leftMargin = (12 * density).toInt()
                bottomMargin = (12 * density).toInt()
            },
        )
        menu = MenuPanel(this, this)
        root.addView(menu, FrameLayout.LayoutParams((560 * density).toInt(), -2, Gravity.CENTER))
        setContentView(root)
        hideSystemBars()

        surfaceView.holder.addCallback(object : SurfaceHolder.Callback {
            override fun surfaceCreated(holder: SurfaceHolder) {
                surface = holder.surface
                service?.decoder?.setSurface(holder.surface)
            }
            override fun surfaceChanged(holder: SurfaceHolder, format: Int, width: Int, height: Int) = Unit
            override fun surfaceDestroyed(holder: SurfaceHolder) {
                surface = null
                service?.decoder?.setSurface(null)
            }
        })
        if (checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(arrayOf(android.Manifest.permission.POST_NOTIFICATIONS), 1)
        }
        root.setOnTouchListener { _, event -> onTouch(event) }
        root.addOnLayoutChangeListener { _, l, t, r, b, ol, ot, orr, ob ->
            if (r - l != orr - ol || b - t != ob - ot) relayout()
        }
        render()
    }

    private val refreshMirror = object : Runnable {
        override fun run() {
            if (service?.mirror != null) menu.render(menuModel())
            root.postDelayed(this, 1_000)
        }
    }

    override fun onStart() {
        super.onStart()
        root.postDelayed(refreshMirror, 1_000)
        val intent = Intent(this, PadBridgeService::class.java)
        startForegroundService(intent)
        bindService(intent, serviceConnection, BIND_AUTO_CREATE)
    }

    override fun onStop() {
        root.removeCallbacks(refreshMirror)
        // The connection stays up in the service (audio, mirror); only the picture stops.
        service?.let {
            it.removeListener(this)
            it.decoder.setSurface(null)
        }
        service = null
        unbindService(serviceConnection)
        super.onStop()
    }

    override fun onStats(stats: DecoderStats) {
        this.stats = stats
        render()
    }

    override fun onDisconnect() = finish()

    private fun menuModel(): MenuPanel.Model {
        val s = service
        val session = s?.mirror
        return MenuPanel.Model(
            state = state,
            mirroring = session != null,
            mirrorDisplay = session?.display.orEmpty(),
            mirrorQuality = s?.mirrorQuality ?: MirrorQuality.BALANCED,
            framesSent = session?.framesSent ?: 0,
            preferredDisplay = s?.prefs?.getString("display", null),
            preferredQuality = s?.prefs?.getString("quality", null)
                ?.let { name -> MirrorQuality.entries.firstOrNull { it.name == name } } ?: MirrorQuality.BALANCED,
        )
    }

    private fun openMenu() {
        volumePanel.dismiss()
        menu.show(menuModel())
    }

    override fun close() {
        // While mirroring the menu is the whole page: closing it means going back to the apps.
        if (service?.mirror != null) moveTaskToBack(true) else menu.hide()
    }

    override fun showVolume() {
        menu.hide()
        if (pcVolume != null) volumePanel.poke()
    }

    override fun disconnect() {
        startService(Intent(this, PadBridgeService::class.java).setAction(PadBridgeService.ACTION_DISCONNECT))
    }

    override fun stopMirror() {
        service?.stopMirror()
    }

    override fun switchMirror(display: DisplayInfo) {
        service?.mirror?.switchDisplay(display.id)
        service?.prefs?.edit()?.putString("display", display.id)?.apply()
        menu.render(menuModel())
    }

    /** Step 1: Android asks the user to share the screen (every time, on Android 14). */
    override fun startMirror(display: DisplayInfo, quality: MirrorQuality) {
        pendingMirror = display to quality
        val projection = getSystemService(android.media.projection.MediaProjectionManager::class.java)
        @Suppress("DEPRECATION")
        startActivityForResult(projection.createScreenCaptureIntent(), REQUEST_SCREEN_CAPTURE)
    }

    /** Step 2: with consent, the service captures; this app steps aside to show the tablet. */
    @Deprecated("Activity result API is not used in this app")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        @Suppress("DEPRECATION")
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode != REQUEST_SCREEN_CAPTURE) return
        val (display, quality) = pendingMirror ?: return
        pendingMirror = null
        val s = service
        if (resultCode != RESULT_OK || data == null || s == null) return
        s.startMirror(resultCode, data, display.id, display.name, quality)
        menu.hide()
        moveTaskToBack(true)
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) hideSystemBars()
    }

    override fun onState(newState: ConnectionState) {
        state = newState
        if (service?.mirror != null && menu.visibility != View.VISIBLE) {
            menu.show(menuModel()) // while mirroring, this app is the mirror's control page
        } else {
            menu.render(menuModel())
        }
        val hostVolume = (newState as? ConnectionState.Connected)?.volume
        if (hostVolume == null) {
            pcVolume = null
            volumePanel.dismiss()
        } else if (android.os.SystemClock.uptimeMillis() - lastVolumeChange > LOCAL_VOLUME_HOLD_MS) {
            // The host's state wins unless the user just changed it here (it may lag behind).
            pcVolume = hostVolume
            volumePanel.show(hostVolume)
        }
        val stream = (newState as? ConnectionState.Connected)?.stream
        if (stream != null && (stream.width != videoW || stream.height != videoH)) {
            videoW = stream.width
            videoH = stream.height
            relayout()
        }
        if (newState !is ConnectionState.Connected || stream != shownStream) {
            stats = stats?.copy(streamDecoded = 0)
            shownStream = stream
        }
        render()
    }

    /** Letterbox the video in the window and publish a new geometry epoch if it changed. */
    private fun relayout() {
        val w = root.width
        val h = root.height
        if (w <= 0 || h <= 0) return
        val box = Geometry.fit(w, h, videoW, videoH)
        surfaceView.layoutParams = FrameLayout.LayoutParams(box.w, box.h).apply {
            leftMargin = box.x
            topMargin = box.y
        }
        @Suppress("DEPRECATION")
        val rotation = (if (Build.VERSION.SDK_INT >= 30) display?.rotation else windowManager.defaultDisplay.rotation) ?: 0
        val next = Geometry(w, h, box, rotation * 90, resources.displayMetrics.densityDpi)
        if (next != geometry) {
            geometry = next
            geometryEpoch = nextGeometryEpoch()
            val message = next.toMessage(geometryEpoch)
            latestGeometry = message
            service?.geometry?.set(message)
        }
    }

    private fun render() {
        val s = stats
        val playing = state is ConnectionState.Connected && s != null && s.streamDecoded > 0 && service?.mirror == null
        cover.visibility = if (playing) View.GONE else View.VISIBLE
        // While mirroring, the menu is the page; the PC status text would only show through it.
        overlay.visibility = if (service?.mirror != null) View.INVISIBLE else View.VISIBLE
        overlay.textSize = if (playing) 12f else 18f
        // The one-line stats sit bottom-right over the video; the full status stays top-left.
        val corner = if (playing) Gravity.BOTTOM or Gravity.END else Gravity.TOP or Gravity.START
        val params = overlay.layoutParams as FrameLayout.LayoutParams
        if (params.gravity != corner) {
            params.gravity = corner
            overlay.layoutParams = params
        }
        overlay.setBackgroundColor(if (playing) 0x66000000 else Color.TRANSPARENT)
        overlay.text = if (playing) overlayText(state as ConnectionState.Connected, s!!) else statusText(BuildConfig.VERSION_NAME, state)
    }

    /** True when the volume keys and panel control the PC (PROTOCOL.md §7.4). */
    private fun pcVolumeControllable(): Boolean {
        val connected = state as? ConnectionState.Connected ?: return false
        return "control.volume" in connected.session.capabilities && pcVolume != null
    }

    private fun setPcVolume(level: Double? = null, muted: Boolean? = null) {
        val current = pcVolume ?: return
        val next = current.copy(level = level ?: current.level, muted = muted ?: current.muted)
        pcVolume = next
        lastVolumeChange = android.os.SystemClock.uptimeMillis()
        service?.connection?.setVolume(level, muted)
        volumePanel.show(next)
        volumePanel.poke()
    }

    override fun onKeyDown(keyCode: Int, event: KeyEvent): Boolean {
        val current = pcVolume
        if (!isVolumeKey(keyCode) || current == null || !pcVolumeControllable()) {
            return super.onKeyDown(keyCode, event)
        }
        when (keyCode) {
            KeyEvent.KEYCODE_VOLUME_MUTE -> setPcVolume(muted = !current.muted)
            // Like GNOME, raising the volume also unmutes.
            KeyEvent.KEYCODE_VOLUME_UP ->
                setPcVolume(level = VolumeState.stepped(current.level, up = true), muted = if (current.muted) false else null)
            KeyEvent.KEYCODE_VOLUME_DOWN -> setPcVolume(level = VolumeState.stepped(current.level, up = false))
        }
        return true
    }

    override fun onKeyUp(keyCode: Int, event: KeyEvent): Boolean =
        if (isVolumeKey(keyCode) && pcVolumeControllable()) true else super.onKeyUp(keyCode, event)

    private fun isVolumeKey(keyCode: Int) = keyCode == KeyEvent.KEYCODE_VOLUME_UP ||
        keyCode == KeyEvent.KEYCODE_VOLUME_DOWN || keyCode == KeyEvent.KEYCODE_VOLUME_MUTE

    /** Direct touch (PROTOCOL.md §8): window pixels -> normalized video contacts. */
    @SuppressLint("ClickableViewAccessibility")
    private fun onTouch(event: MotionEvent): Boolean {
        if (menu.visibility == View.VISIBLE) {
            // A tap beside the menu closes it (while mirroring, the menu is the whole page).
            if (event.actionMasked == MotionEvent.ACTION_DOWN && service?.mirror == null) menu.hide()
            return true
        }
        if (service?.mirror != null) return true
        val g = geometry ?: return true
        if (state !is ConnectionState.Connected) return true
        val action = when (event.actionMasked) {
            MotionEvent.ACTION_DOWN -> TouchAction.DOWN
            MotionEvent.ACTION_POINTER_DOWN -> TouchAction.POINTER_DOWN
            MotionEvent.ACTION_MOVE -> TouchAction.MOVE
            MotionEvent.ACTION_POINTER_UP -> TouchAction.POINTER_UP
            MotionEvent.ACTION_UP -> TouchAction.UP
            MotionEvent.ACTION_CANCEL -> TouchAction.CANCEL
            else -> return true
        }
        val pointers = (0 until event.pointerCount).map { Pointer(event.getPointerId(it), event.getX(it), event.getY(it)) }
        val actionPointer = pointers.getOrNull(event.actionIndex)
        val contacts = touchMapper.contacts(action, actionPointer, pointers, g.content)
        if (contacts.isNotEmpty()) {
            service?.connection?.sendInput(
                JSONObject().put("type", "touch").put("t_us", event.eventTime * 1000).put("epoch", geometryEpoch)
                    .put("contacts", org.json.JSONArray(contacts)),
            )
        }
        return true
    }

    private fun hideSystemBars() {
        window.insetsController?.let {
            it.hide(WindowInsets.Type.systemBars())
            it.systemBarsBehavior = WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
        }
    }

    companion object {
        /** Process-wide, so a reopened activity never reuses an epoch the service's connection sent. */
        private val epochs = java.util.concurrent.atomic.AtomicLong(0)
        private fun nextGeometryEpoch() = epochs.incrementAndGet()

        private const val REQUEST_SCREEN_CAPTURE = 7

        /** How long a local volume change outranks the host's possibly older report. */
        private const val LOCAL_VOLUME_HOLD_MS = 1_000L
        private const val DEFAULT_W = 1792
        private const val DEFAULT_H = 1280

        /** One-line overlay while video plays. */
        fun overlayText(state: ConnectionState.Connected, stats: DecoderStats): String {
            val rtt = state.rttMs?.let { "%.1f ms".format(Locale.ROOT, it) } ?: "–"
            val stream = state.stream?.let { "${it.width}x${it.height} ${it.encoder}" } ?: "–"
            val touch = state.inputStatus?.let { " · touch $it" } ?: ""
            return "PadBridge · rtt $rtt · $stream · %.1f fps · %d frames · %d dropped%s"
                .format(Locale.ROOT, stats.fps, stats.decoded, stats.dropped, touch)
        }

        fun statusText(versionName: String, state: ConnectionState): String {
            val host = when (state) {
                ConnectionState.NotPaired -> "not paired — run `padbridge pair` on the computer"
                ConnectionState.Connecting -> "connecting…"
                is ConnectionState.Connected -> "connected · session ${state.session.sessionId.take(8)}" +
                    (state.rttMs?.let { " · rtt %.1f ms".format(Locale.ROOT, it) } ?: "")
                is ConnectionState.Disconnected -> "waiting (${state.reason})"
                is ConnectionState.AuthFailed -> "pairing rejected — run `padbridge pair` again"
            }
            val lines = mutableListOf(
                "PadBridge $versionName · protocol ${ProtocolVersion.STRING}",
                "",
                row("host", host),
            )
            if (state is ConnectionState.Connected) {
                lines += row("caps", state.session.capabilities.sorted().joinToString(", "))
                val status = state.hostStatus
                if (status == null) {
                    lines += row("status", "waiting for host status…")
                } else {
                    for (key in HostStatus.COMPONENTS) {
                        val c = status.components.getValue(key)
                        val name = if (c.name.isNotEmpty()) " (${c.name})" else ""
                        lines += row(key, "${c.state}$name")
                        if (c.detail.isNotEmpty()) lines += row("", c.detail)
                    }
                }
                state.stream?.let { lines += row("video", "${it.width}x${it.height}@${it.fps} ${it.encoder} · waiting for first frame") }
            }
            return lines.joinToString("\n")
        }

        private fun row(label: String, value: String) = "%-8s %s".format(Locale.ROOT, label, value).trimEnd()
    }
}
