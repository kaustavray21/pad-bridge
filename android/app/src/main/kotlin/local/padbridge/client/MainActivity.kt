package local.padbridge.client

import local.padbridge.client.protocol.MirrorStatus
import local.padbridge.client.ui.CameraUse
import local.padbridge.client.camera.CameraSession
import androidx.activity.ComponentActivity
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.ComposeView
import android.content.ComponentName
import android.content.Intent
import android.content.ServiceConnection
import android.content.pm.ActivityInfo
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
import local.padbridge.client.protocol.HostAddress
import local.padbridge.client.protocol.PairingState
import local.padbridge.client.protocol.HostStatus
import local.padbridge.client.protocol.Pointer
import local.padbridge.client.protocol.ProtocolVersion
import local.padbridge.client.protocol.TouchAction
import local.padbridge.client.protocol.TouchMapper
import local.padbridge.client.protocol.VolumeState
import androidx.compose.ui.graphics.asImageBitmap
import local.padbridge.client.ui.AppUi
import local.padbridge.client.ui.LaunchableApp
import local.padbridge.client.ui.Mode
import local.padbridge.client.ui.MirrorRun
import local.padbridge.client.ui.PadBridgeApp
import local.padbridge.client.ui.Screen
import local.padbridge.client.ui.StatsLine
import local.padbridge.client.ui.pageFor
import local.padbridge.client.ui.pcList
import local.padbridge.client.ui.ThemeChoice
import local.padbridge.client.ui.UiActions
import local.padbridge.client.video.DecoderStats
import org.json.JSONObject

/**
 * The app: a Home page to choose a mode (MODES_SECOND_SCREEN_PLAN.md §6), the PC picture in
 * Extend mode, and a control page while mirroring. Rotation is handled in place
 * (configChanges in the manifest), so it only changes the geometry, not the connection.
 * The connection itself lives in [PadBridgeService], which outlives this activity.
 */
class MainActivity : ComponentActivity(), PadBridgeService.Listener, UiActions {
    private lateinit var root: FrameLayout
    private lateinit var surfaceView: SurfaceView
    private lateinit var overlay: TextView
    private lateinit var cover: View
    private lateinit var volumePanel: VolumePanel
    private var ui by mutableStateOf(AppUi())
    private var screen = Screen.HOME
    /** The connection a second screen was started on: it dies with that connection. */
    private var secondScreenSession: String? = null
    private var mirrorShown = false
    private val prefs by lazy { getSharedPreferences("mirror", MODE_PRIVATE) }
    private val settings by lazy { AppSettings(this) }
    /** Mirror the user chose, waiting for Android's screen-capture consent. */
    private var pendingMirror: Pair<DisplayInfo, MirrorQuality>? = null
    private val voice by lazy {
        VoiceTyping(this, onState = { ui = ui.copy(voice = it) }, onText = ::typeText, onProblem = ::say)
    }
    private val microphone = registerForActivityResult(ActivityResultContracts.RequestPermission()) { allowed ->
        if (allowed) voice.start() else say("Voice typing needs the microphone. You can allow it in Android's settings.")
    }
    private var wantedCamera = CameraUse.OFF
    private val cameraPermission = registerForActivityResult(ActivityResultContracts.RequestPermission()) { allowed ->
        if (allowed) chooseCamera(wantedCamera) else say("The PC can only use the camera if you allow it in Android's settings.")
    }

    /** The PC's camera state when this camera was switched on; only a newer one counts. */
    private var cameraBaseline: MirrorStatus? = null
    private val screenCapture = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        val (display, quality) = pendingMirror ?: return@registerForActivityResult
        pendingMirror = null
        val s = service
        val data = result.data
        if (result.resultCode != RESULT_OK || data == null || s == null) return@registerForActivityResult
        s.startMirror(result.resultCode, data, display.id, display.name, quality)
        screen = Screen.MIRRORING
        refresh()
        moveTaskToBack(true) // show the tablet's own apps; they appear on the PC display
    }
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
            if (s.mirror != null) screen = Screen.MIRRORING
            if ((s.state as? ConnectionState.Connected)?.secondScreen?.running == true) {
                screen = Screen.SECOND_SCREEN
                loadApps()
            }
            ui = ui.copy(deviceName = s.identity.name)
            if (screen == Screen.DEVICES) s.choosePc(true)
            s.addListener(this@MainActivity)
            onAsk(s.ask)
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
    private val statsLine = StatsLine()
    private val rerender = Runnable { render() }
    private var overlayShown = true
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
        // The app's UI (Compose) sits above the picture. Where it draws nothing, touches fall
        // through to the PC picture below; the volume HUD stays on top of everything.
        val compose = ComposeView(this).apply { setContent { PadBridgeApp(ui, this@MainActivity) } }
        root.addView(compose, root.indexOfChild(volumePanel), FrameLayout.LayoutParams(-1, -1))
        screen = if (prefs.getString("mode", null) == Mode.EXTEND.name) Screen.EXTEND else Screen.HOME
        ui = ui.copy(
            screen = screen,
            theme = settings.theme,
            mode = prefs.getString("mode", null)?.let { m -> Mode.entries.firstOrNull { it.name == m } } ?: Mode.EXTEND,
            display = prefs.getString("display", null),
            tvSize = prefs.getString("tv_size", null) ?: "compact",
            tvRecents = local.padbridge.client.tv.TvApps.recents(this),
            keepStats = prefs.getBoolean("keep_stats", false),
            keyboard = settings.keyboard,
            keyboardScale = settings.keyboardScale,
            camera = if (settings.cameraAutomatic) CameraUse.AUTO else CameraUse.OFF,
            quality = prefs.getString("quality", null)?.let { q -> MirrorQuality.entries.firstOrNull { it.name == q } }
                ?: MirrorQuality.BALANCED,
        )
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

    /** While mirroring, the page's frame count follows the encoder. */
    private val refreshMirror = object : Runnable {
        override fun run() {
            // The quick settings can switch Wireless debugging while this page stays open.
            if (service?.mirror != null || ui.wirelessDebuggingOff != wirelessDebuggingOff()) refresh()
            root.postDelayed(this, 1_000)
        }
    }

    override fun onStart() {
        super.onStart()
        getSystemService(android.hardware.display.DisplayManager::class.java).registerDisplayListener(turns, null)
        root.postDelayed(refreshMirror, 1_000)
        val intent = Intent(this, PadBridgeService::class.java)
        startForegroundService(intent)
        bindService(intent, serviceConnection, BIND_AUTO_CREATE)
    }

    override fun onStop() {
        stopCamera()
        getSystemService(android.hardware.display.DisplayManager::class.java).unregisterDisplayListener(turns)
        voice.cancel()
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
        if (screen == Screen.EXTEND) refresh()
    }

    override fun onDisconnect() = finish()

    override fun onSearch() = showPcs()

    override fun onNetwork(connected: Boolean) = showPcs()

    /** The Devices page: paired PCs and those found on this network. */
    private fun showPcs() {
        val s = service ?: return
        if (screen != Screen.DEVICES) return
        val pcs = pcList(s.pcs(), s.search.results, state, s.awaited?.keyId, System.currentTimeMillis(), java.time.ZoneId.systemDefault())
        ui = ui.copy(pcs = pcs, wifi = s.onNetwork, search = s.search.state, pairing = s.pairingState)
    }

    override fun onPairing(state: PairingState) = showPcs()

    override fun onAsk(ask: PcAsk?) {
        ui = ui.copy(ask = ask, chosenPc = service?.selected?.name)
    }

    override fun answerAsk(yes: Boolean) {
        val s = service ?: return
        if (yes && s.ask?.action == PcAsk.PAIR) openDevices() // the code is compared there
        s.answerAsk(yes)
        refresh()
    }

    /** Leaving the Devices page ends its search, and a pairing with it. */
    private fun open(page: Screen) {
        if (screen == Screen.DEVICES && page != Screen.DEVICES) service?.choosePc(false)
        screen = page
        refresh()
    }

    override fun openDevices() {
        service?.choosePc(true)
        open(Screen.DEVICES)
    }

    override fun openWirelessDebugging() {
        // The extras scroll to the switch on most devices; the others just open the page.
        val row = "toggle_adb_wireless"
        val intent = Intent(android.provider.Settings.ACTION_APPLICATION_DEVELOPMENT_SETTINGS)
            .putExtra(":settings:fragment_args_key", row)
            .putExtra(":settings:show_fragment_args", Bundle().apply { putString(":settings:fragment_args_key", row) })
        try {
            startActivity(intent)
        } catch (e: android.content.ActivityNotFoundException) {
            android.widget.Toast.makeText(this, "Open Android's settings and search for Wireless debugging", android.widget.Toast.LENGTH_LONG).show()
        }
    }

    /** False as well when Android does not say: the PC then finds out by trying. */
    private fun wirelessDebuggingOff(): Boolean = try {
        android.provider.Settings.Global.getInt(contentResolver, "adb_wifi_enabled") == 0
    } catch (e: android.provider.Settings.SettingNotFoundException) {
        false
    } catch (e: SecurityException) {
        false
    }

    override fun closePairing() {
        service?.endPairing()
        showPcs()
    }

    override fun searchPcs() {
        service?.search?.search()
    }

    override fun connectTo(keyId: String) {
        service?.connectTo(keyId)
        refresh()
    }

    override fun forgetPc(keyId: String) {
        service?.forget(keyId)
        refresh()
    }

    override fun renameDevice(name: String) {
        val s = service ?: return
        s.rename(name)
        ui = ui.copy(deviceName = s.identity.name)
    }

    override fun pairWith(address: HostAddress) {
        service?.pairWith(address)
    }

    override fun answerCode(same: Boolean) {
        service?.answerCode(same)
    }

    /** Rebuild the UI model from the service and the user's choices. */
    private fun refresh() {
        val s = service
        val session = s?.mirror
        val connected = state as? ConnectionState.Connected
        val second = connected?.secondScreen
        val sessionId = connected?.session?.sessionId
        if (second?.running == true) secondScreenSession = sessionId
        var modeEnded = false
        // It ends on the PC, or with the USB connection it ran on.
        if (secondScreenSession != null && (sessionId != secondScreenSession || second?.running == false)) {
            secondScreenSession = null
            modeEnded = true
            if (second?.state == "failed") android.widget.Toast.makeText(this, second.detail, android.widget.Toast.LENGTH_LONG).show()
        }
        if (s != null) {
            if (mirrorShown && session == null) modeEnded = true
            mirrorShown = session != null
            screen = pageFor(screen, mirroring = session != null, secondScreen = secondScreenSession != null)
        }
        // The tablet's sound goes back to the tablet when a mode that moved it ends.
        if (modeEnded && connected?.tabletAudio?.output?.let { it != "tablet" } == true) {
            s?.connection?.setTabletAudio("tablet")
        }
        ui = ui.copy(
            state = state,
            screen = screen,
            waitingFor = s?.awaited?.let { it.name.ifEmpty { "the PC" } },
            mirror = session?.let {
                MirrorRun(
                    it.display,
                    connected?.displays?.firstOrNull { d -> d.id == it.display }?.name ?: s.mirrorDisplayName,
                    s.mirrorQuality, it.framesSent, connected?.mirror,
                )
            },
            wirelessDebuggingOff = wirelessDebuggingOff(),
            pcVisible = screen == Screen.EXTEND && stats?.streamDecoded?.let { it > 0 } == true,
        )
        showPcs()
        render()
    }

    override fun selectMode(mode: Mode) {
        ui = ui.copy(mode = mode)
    }

    override fun selectDisplay(id: String) {
        prefs.edit().putString("display", id).apply()
        ui = ui.copy(display = id)
    }

    override fun selectQuality(quality: MirrorQuality) {
        prefs.edit().putString("quality", quality.name).apply()
        ui = ui.copy(quality = quality)
    }

    override fun start() {
        prefs.edit().putString("mode", ui.mode.name).apply()
        when (ui.mode) {
            Mode.EXTEND -> {
                screen = Screen.EXTEND
                service?.connection?.requestKeyframe() // the picture may be stale
                refresh()
            }
            Mode.MIRROR -> {
                val display = ui.chosenDisplay ?: return
                pendingMirror = display to ui.quality
                // Android asks every time (Android 14); the result arrives in screenCapture.
                screenCapture.launch(getSystemService(android.media.projection.MediaProjectionManager::class.java).createScreenCaptureIntent())
            }
            Mode.SECOND_SCREEN -> {
                val display = ui.chosenDisplay ?: return
                service?.mirror?.stop("replaced by the second screen")
                service?.connection?.startSecondScreen(display.id, ui.quality.name.lowercase(), ui.tvSize)
                secondScreenSession = (state as? ConnectionState.Connected)?.session?.sessionId
                screen = Screen.SECOND_SCREEN
                loadApps()
                refresh()
            }
        }
    }

    override fun stopMirror() {
        service?.stopMirror()
    }

    override fun switchMirror(id: String) {
        service?.mirror?.switchDisplay(id)
        selectDisplay(id)
        refresh()
    }

    override fun chooseSound(id: String) {
        service?.connection?.setSoundOutput(id)
    }

    override fun setVolume(level: Double) = setPcVolume(level = level, showHud = false)

    override fun toggleMute() {
        pcVolume?.let { setPcVolume(muted = !it.muted, showHud = false) }
    }

    override fun setKeepStats(keep: Boolean) {
        prefs.edit().putBoolean("keep_stats", keep).apply()
        ui = ui.copy(keepStats = keep)
        render()
    }

    override fun setKeyboard(on: Boolean) {
        settings.keyboard = on
        ui = ui.copy(keyboard = on)
    }

    override fun setKeyboardScale(scale: Float) {
        settings.keyboardScale = scale
        ui = ui.copy(keyboardScale = scale)
    }

    override fun typeText(text: String) {
        service?.connection?.typeText(text)
    }

    override fun typeKey(keysym: Int) {
        service?.connection?.typeKey(keysym)
    }

    override fun toggleVoice() = when {
        ui.voice != null -> voice.finish()
        checkSelfPermission(android.Manifest.permission.RECORD_AUDIO) == android.content.pm.PackageManager.PERMISSION_GRANTED -> voice.start()
        else -> microphone.launch(android.Manifest.permission.RECORD_AUDIO)
    }

    override fun cancelVoice() = voice.cancel()

    override fun useCamera(use: CameraUse) {
        wantedCamera = use
        when {
            use == CameraUse.OFF -> chooseCamera(use)
            checkSelfPermission(android.Manifest.permission.CAMERA) == android.content.pm.PackageManager.PERMISSION_GRANTED -> chooseCamera(use)
            else -> cameraPermission.launch(android.Manifest.permission.CAMERA)
        }
    }

    private fun chooseCamera(use: CameraUse) {
        settings.cameraAutomatic = use == CameraUse.AUTO
        stopCamera()
        ui = ui.copy(camera = use)
        if (use == CameraUse.AUTO) followCamera(state as? ConnectionState.Connected) else if (use != CameraUse.OFF) startCamera(use)
    }

    private fun startCamera(use: CameraUse) {
        val s = service ?: return
        stopCamera()
        cameraBaseline = (state as? ConnectionState.Connected)?.camera
        lateinit var session: CameraSession
        session = CameraSession(
            this, front = use != CameraUse.BACK, control = s.connection::cameraControl, sink = s.connection::cameraUnit,
            onEnded = { reason ->
                root.post {
                    if (s.camera !== session) return@post
                    s.camera = null
                    ui = ui.copy(camera = restingCamera())
                    if (reason != null) say(reason)
                }
            },
        )
        s.camera = session
        ui = ui.copy(camera = use)
        session.start(turnedBy())
    }

    /** What stays chosen when the camera is off. */
    private fun restingCamera() = if (settings.cameraAutomatic) CameraUse.AUTO else CameraUse.OFF

    private fun stopCamera() {
        val s = service ?: return
        s.camera?.stop()
        s.camera = null
        ui = ui.copy(camera = restingCamera())
    }

    /** Also hears of half a turn, which changes nothing else for an app. */
    private val turns = object : android.hardware.display.DisplayManager.DisplayListener {
        override fun onDisplayChanged(id: Int) {
            if (id == display?.displayId) service?.camera?.turned(turnedBy())
        }

        override fun onDisplayAdded(id: Int) = Unit
        override fun onDisplayRemoved(id: Int) = Unit
    }

    /** How far this screen is turned, in degrees. */
    private fun turnedBy() = (display?.rotation ?: 0) * 90

    /** The PC ended the camera, or is gone. */
    private fun followCamera(connected: ConnectionState.Connected?) {
        val automatic = settings.cameraAutomatic
        if (service?.camera == null) {
            val allowed = checkSelfPermission(android.Manifest.permission.CAMERA) == android.content.pm.PackageManager.PERMISSION_GRANTED
            if (automatic && allowed && connected?.cameraWanted == true && lifecycle.currentState.isAtLeast(androidx.lifecycle.Lifecycle.State.STARTED)) {
                startCamera(CameraUse.AUTO)
            }
            return
        }
        if (automatic && connected?.cameraWanted == false) return stopCamera()
        val host = connected?.camera
        val over = host != null && host !== cameraBaseline && host.ended
        if (connected == null || over) stopCamera()
        if (over && host?.state == "failed") say(host.detail.ifEmpty { "The PC could not use the camera" })
    }

    private fun say(text: String) = android.widget.Toast.makeText(this, text, android.widget.Toast.LENGTH_LONG).show()

    override fun openOnPc(url: String) {
        service?.connection?.openOnPc(url)
        android.widget.Toast.makeText(this, "Opening on the PC…", android.widget.Toast.LENGTH_SHORT).show()
    }

    override fun chooseTabletSound(id: String) {
        service?.connection?.setTabletAudio(id)
    }

    /** Opens the app on the second display directly (and remembers it); the PC is the fallback. */
    override fun openOnTv(packageName: String) {
        val displayId = ui.secondScreen?.androidDisplay
        if (displayId == null || !local.padbridge.client.tv.TvApps.open(this, packageName, displayId)) {
            service?.connection?.openOnSecondScreen(packageName)
            local.padbridge.client.tv.TvApps.remember(this, packageName)
        }
        ui = ui.copy(tvRecents = local.padbridge.client.tv.TvApps.recents(this))
    }

    override fun selectTvSize(size: String) {
        prefs.edit().putString("tv_size", size).apply()
        ui = ui.copy(tvSize = size)
    }

    override fun secondScreenKey(key: String) {
        service?.connection?.secondScreenKey(key)
    }

    override fun switchSecondScreen(id: String) {
        selectDisplay(id)
        service?.connection?.startSecondScreen(id, ui.quality.name.lowercase(), ui.tvSize) // the PC replaces the old one
    }

    override fun stopSecondScreen() {
        service?.connection?.stopSecondScreen()
        if (ui.secondScreen?.running == true) return
        secondScreenSession = null // nothing running on the PC: just leave
        goHome()
    }

    /** Launchable apps for "Open an app on the TV", read once in the background. */
    private fun loadApps() {
        if (ui.apps.isNotEmpty()) return
        Thread {
            val pm = packageManager
            val intent = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
            val size = (48 * resources.displayMetrics.density).toInt()
            val apps = pm.queryIntentActivities(intent, 0)
                .filter { it.activityInfo.packageName != packageName }
                .distinctBy { it.activityInfo.packageName }
                .map { info ->
                    val bitmap = runCatching {
                        val d = info.loadIcon(pm)
                        android.graphics.Bitmap.createBitmap(size, size, android.graphics.Bitmap.Config.ARGB_8888).also {
                            d.setBounds(0, 0, size, size)
                            d.draw(android.graphics.Canvas(it))
                        }
                    }.getOrNull()
                    LaunchableApp(info.activityInfo.packageName, info.loadLabel(pm).toString(), bitmap?.asImageBitmap())
                }
                .sortedBy { it.label.lowercase() }
            runOnUiThread { ui = ui.copy(apps = apps) }
        }.start()
    }

    override fun goHome() = open(Screen.HOME)

    override fun openSettings() = open(Screen.SETTINGS)

    override fun selectTheme(theme: ThemeChoice) {
        settings.theme = theme
        ui = ui.copy(theme = theme)
    }

    override fun backToApps() {
        moveTaskToBack(true)
    }

    /** Stays disconnected until the user connects again; the app stays open for that. */
    override fun disconnect() {
        service?.disconnect()
        if (screen == Screen.EXTEND) goHome() else refresh() // no picture without the PC
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) hideSystemBars()
    }

    override fun onState(newState: ConnectionState) {
        state = newState
        followCamera(newState as? ConnectionState.Connected)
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
        refresh()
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
        ui = ui.copy(picture = box)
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
        val playing = screen == Screen.EXTEND && state is ConnectionState.Connected && s != null && s.streamDecoded > 0
        cover.visibility = if (playing) View.GONE else View.VISIBLE
        // The diagnostic text belongs to the PC picture; Home and the mirror page have their own.
        overlay.visibility = if (screen == Screen.EXTEND) View.VISIBLE else View.INVISIBLE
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
        followOrientation()
        root.removeCallbacks(rerender)
        val remaining = if (playing) {
            statsLine.remainingMs((state as ConnectionState.Connected).session.sessionId, android.os.SystemClock.uptimeMillis())
        } else {
            0
        }
        if (remaining > 0) root.postDelayed(rerender, remaining)
        showOverlay(!playing || remaining > 0 || ui.keepStats)
    }

    /** Tablets stay in landscape. A phone is held as the user likes, except to see the PC's wide picture. */
    private fun followOrientation() {
        val phone = resources.configuration.smallestScreenWidthDp < PHONE_BELOW_DP
        val wanted = if (phone && screen != Screen.EXTEND) ActivityInfo.SCREEN_ORIENTATION_USER else ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
        if (requestedOrientation != wanted) requestedOrientation = wanted
    }

    /** Shows the diagnostic text at once, or fades it out. */
    private fun showOverlay(show: Boolean) {
        if (show == overlayShown) return
        overlayShown = show
        overlay.animate().cancel()
        if (show) overlay.alpha = 1f else overlay.animate().alpha(0f).setDuration(FADE_MS).start()
    }

    /** True when the volume keys and panel control the PC (PROTOCOL.md §7.4). */
    private fun pcVolumeControllable(): Boolean {
        val connected = state as? ConnectionState.Connected ?: return false
        return "control.volume" in connected.session.capabilities && pcVolume != null
    }

    private fun setPcVolume(level: Double? = null, muted: Boolean? = null, showHud: Boolean = true) {
        val current = pcVolume ?: return
        val next = current.copy(level = level ?: current.level, muted = muted ?: current.muted)
        pcVolume = next
        lastVolumeChange = android.os.SystemClock.uptimeMillis()
        service?.connection?.setVolume(level, muted)
        volumePanel.show(next)
        if (showHud) volumePanel.poke()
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
        if (screen != Screen.EXTEND) return true // only the PC picture sends touch to the PC
        val g = geometry ?: return true
        if (state !is ConnectionState.Connected) return true
        if (event.actionMasked == MotionEvent.ACTION_DOWN) ui = ui.copy(tapX = event.x.toInt())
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

        /** How long a local volume change outranks the host's possibly older report. */
        private const val LOCAL_VOLUME_HOLD_MS = 1_000L
        private const val FADE_MS = 400L
        private const val PHONE_BELOW_DP = 600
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
                ConnectionState.NotPaired -> "not paired — open the controls, choose Change mode, then Devices"
                ConnectionState.Connecting -> "connecting…"
                ConnectionState.Idle -> "disconnected"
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
