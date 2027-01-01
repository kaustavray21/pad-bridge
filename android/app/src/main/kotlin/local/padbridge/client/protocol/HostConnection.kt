package local.padbridge.client.protocol

import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.net.Socket
import java.net.SocketTimeoutException
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicLong
import org.json.JSONObject

/**
 * [fingerprint] is the PC's certificate to accept over Wi-Fi; null when paired for USB only.
 * [hostId] tells which PC this key is for (PROTOCOL.md §1.1); null until the PC has said so.
 */
class Credentials(
    val keyId: String,
    val key: ByteArray,
    val fingerprint: ByteArray? = null,
    val hostId: String? = fingerprint?.let(::hostIdOf),
) {
    companion object {
        fun hostIdOf(fingerprint: ByteArray): String = fingerprint.take(8).joinToString("") { "%02x".format(it) }
    }
}

/** One thing to try: a [route], and the PCs that may answer there. */
class Attempt(val route: Route, val pcs: List<Credentials>)

/** A PC answered, but it is not one that is wanted now. */
class UnknownPcException : IOException("the cable leads to another PC")

sealed interface ConnectionState {
    data object NotPaired : ConnectionState
    data object Connecting : ConnectionState
    /** Paired, but not to connect now: disconnected by the user, or no PC connects by itself. */
    data object Idle : ConnectionState
    data class Connected(
        val session: Session,
        val hostStatus: HostStatus? = null,
        val rttMs: Double? = null,
        val stream: StreamConfig? = null,
        /** Status of the latest input_ack (accepted, not_ready, stale_geometry, ...). */
        val inputStatus: String? = null,
        /** The text box on this monitor that has the cursor (protocol 1.9, input.text_focus). */
        val textFocus: TextFocus? = null,
        /** The PC's output volume (protocol 1.2, control.volume), once the host reports it. */
        val volume: VolumeState? = null,
        /** PC displays the tablet can mirror to (protocol 1.3, video.mirror). */
        val displays: List<DisplayInfo> = emptyList(),
        /** The PC's mirror viewer, while a mirror runs or just ended. */
        val mirror: MirrorStatus? = null,
        /** The PC's virtual camera (§7.10), once this device's camera was switched on. */
        val camera: MirrorStatus? = null,
        /** An app on the PC looks at this device's camera now (§7.10). */
        val cameraWanted: Boolean = false,
        /** The PC's sound outputs (protocol 1.4, audio.outputs). */
        val soundOutputs: List<SoundOutput> = emptyList(),
        /** The second screen on a PC display (protocol 1.5), while it runs or just ended. */
        val secondScreen: SecondScreenStatus? = null,
        /** Where the tablet's own sound plays (protocol 1.5). */
        val tabletAudio: TabletAudioStatus = TabletAudioStatus(),
        /** The PC's address when connected over the local network; null over USB. */
        val address: HostAddress? = null,
    ) : ConnectionState {
        val wireless: Boolean get() = address != null
    }
    data class Disconnected(val reason: String) : ConnectionState
    /** The PC refused the key [keyId]: it was probably removed there. */
    data class AuthFailed(val detail: String, val keyId: String? = null) : ConnectionState
}

/**
 * Client connection loop (PROTOCOL.md §1, §5): try each route in order, handshake,
 * answer and send heartbeats, and reconnect after any failure. A reader thread only reads the
 * socket; everything received is handled in order on the connection thread, which also calls
 * [listener].
 */
class HostConnection(
    /** What to try now, best first (USB before Wi-Fi); empty to stay
     *  disconnected, null while no PC is paired. */
    private val attempts: () -> List<Attempt>?,
    private val handshake: (Credentials) -> ClientHandshake,
    private val listener: (ConnectionState) -> Unit,
    private val retryDelayMs: Long = 1_000,
    private val authRetryDelayMs: Long = 15_000,
    /** Used instead once nobody has been watching (see [idle]) for a while and the PC stays away. */
    private val idleRetryDelayMs: Long = 15_000,
    private val idle: () -> Boolean = { false },
    private val usbProbeMs: Long = 3_000,
    private val handshakeTimeoutMs: Int = 5_000,
    private val lanConnectTimeoutMs: Int = 3_000,
    /** Current geometry message (with its epoch), or null until the surface is laid out. */
    private val geometry: () -> JSONObject? = { null },
    /** The user ended the session on the PC, so do not come back unasked (§5). */
    private val onHostDisconnect: () -> Unit = {},
    private val video: VideoSink? = null,
    private val audio: AudioSink? = null,
    /** The host asks the mirror encoder for a keyframe (§7.5); called on the connection thread. */
    private val onMirrorKeyframeRequest: () -> Unit = {},
    /** The same for the camera (§7.10). */
    private val onCameraKeyframeRequest: () -> Unit = {},
) {
    private val mirrorOut = MirrorQueue()
    private var mirrorThread: Thread? = null
    private val cameraOut = MirrorQueue()
    private var cameraThread: Thread? = null
    private val keyframeWanted = AtomicBoolean(false)
    private val outgoingControl = LinkedBlockingQueue<JSONObject>()
    private var pendingVolume: JSONObject? = null
    private val outgoingInput = LinkedBlockingQueue<JSONObject>()
    private val inputSeq = AtomicLong(0)
    @Volatile private var currentIo: FrameIo? = null
    private var inputThread: Thread? = null

    /**
     * Thread-safe: send an input message (touch, pointer, ...) as soon as possible on the
     * input writer thread, ahead of anything the connection loop is doing (§2.1). `seq` is
     * assigned here and increases across all input types (§8). Dropped while not connected.
     * Under backlog only moves are dropped: losing an up or cancel would leave a finger stuck
     * down on the host.
     */
    fun sendInput(message: JSONObject) {
        if (currentIo == null) return
        if (outgoingInput.size >= MAX_PENDING_INPUT && isMove(message)) return
        outgoingInput.offer(message.put("seq", inputSeq.incrementAndGet()))
    }

    /** Thread-safe: type [text] on the PC (PROTOCOL.md §8). */
    fun typeText(text: String) = sendInput(typed("text").put("text", text))

    /** Thread-safe: press and release a key, named by its X11 [keysym]. */
    fun typeKey(keysym: Int) {
        for (pressed in listOf(true, false)) sendInput(typed("key").put("keysym", keysym).put("pressed", pressed))
    }

    private fun typed(type: String) = JSONObject().put("type", type).put("t_us", System.nanoTime() / 1000)

    private fun isMove(message: JSONObject): Boolean {
        val contacts = message.optJSONArray("contacts") ?: return false
        return (0 until contacts.length()).all { contacts.getJSONObject(it).optString("action") == "move" }
    }

    private fun inputLoop() {
        while (true) {
            val message = try {
                outgoingInput.take()
            } catch (e: InterruptedException) {
                return
            }
            try {
                currentIo?.send(message)
            } catch (e: IOException) {
                // The connection loop notices the broken socket and reconnects.
            }
        }
    }

    /**
     * Thread-safe: change the PC's output volume (PROTOCOL.md §7.4). Levels are absolute, so
     * rapid changes (a held key, a dragged slider) collapse into the latest one.
     */
    @Synchronized
    fun setVolume(level: Double? = null, muted: Boolean? = null) {
        if (currentIo == null || (level == null && muted == null)) return
        val message = pendingVolume ?: JSONObject().put("type", "volume")
        level?.let { message.put("level", it.coerceIn(0.0, 1.0)) }
        muted?.let { message.put("muted", it) }
        pendingVolume = message
    }

    @Synchronized
    private fun takeVolume(): JSONObject? = pendingVolume.also { pendingVolume = null }

    /**
     * Thread-safe mirror output (§7.5), sent in order on its own thread after input and
     * control. Dropped while not connected; [mirrorUnit] returns false when a unit was
     * dropped, so the encoder can make a keyframe.
     */
    fun mirrorControl(message: JSONObject) {
        if (currentIo != null) mirrorOut.control(message)
    }

    fun mirrorUnit(unit: AccessUnit): Boolean = currentIo != null && mirrorOut.offer(unit)

    /** The same for the camera (§7.10). */
    fun cameraControl(message: JSONObject) {
        if (currentIo != null) cameraOut.control(message)
    }

    fun cameraUnit(unit: AccessUnit): Boolean = currentIo != null && cameraOut.offer(unit)

    private fun sendLoop(queue: MirrorQueue, channel: Channel) {
        while (true) {
            val item = try {
                queue.take()
            } catch (e: InterruptedException) {
                return
            }
            val io = currentIo ?: continue
            try {
                when (item) {
                    is MirrorQueue.Item.Control -> io.send(item.message)
                    // One chunk at a time, so input and control frames can go in between (§2.1).
                    is MirrorQueue.Item.Unit -> Chunker.chunk(item.unit, channel).forEach(io::sendFrame)
                }
            } catch (e: IOException) {
                // The connection loop notices the broken socket and reconnects.
            }
        }
    }

    /** Thread-safe: make [id] the PC's sound output (PROTOCOL.md §7.6). */
    fun setSoundOutput(id: String) = sendControl(JSONObject().put("type", "audio_output").put("id", id))

    /** Thread-safe: open an https link in the PC's browser (PROTOCOL.md §7.7). */
    fun openOnPc(url: String) {
        if (url.startsWith("https://")) sendControl(JSONObject().put("type", "open_url").put("url", url))
    }

    /** Thread-safe: give PC display [display] its own Android desktop (PROTOCOL.md §7.8). */
    fun startSecondScreen(display: String, quality: String, size: String = "compact") = sendControl(
        JSONObject().put("type", "second_screen_start").put("display", display).put("quality", quality).put("size", size),
    )

    /** Thread-safe: "back", "home", "recents", or "forward" on the second screen. */
    fun secondScreenKey(key: String) = sendControl(JSONObject().put("type", "second_screen_key").put("key", key))

    fun stopSecondScreen() = sendControl(JSONObject().put("type", "second_screen_stop").put("reason", "user"))

    /** Thread-safe: open the app [packageName] on the second screen. */
    fun openOnSecondScreen(packageName: String) =
        sendControl(JSONObject().put("type", "second_screen_app").put("package", packageName))

    /** Thread-safe: play the tablet's sound on "tablet" or a PC output id (PROTOCOL.md §7.9). */
    fun setTabletAudio(output: String) = sendControl(JSONObject().put("type", "tablet_audio").put("output", output))

    private fun sendControl(message: JSONObject) {
        if (currentIo != null) outgoingControl.offer(message)
    }

    /** Thread-safe: ask the host to resend a keyframe (decoder error or startup). */
    fun requestKeyframe() = keyframeWanted.set(true)

    @Volatile private var running = false
    private var thread: Thread? = null

    @Synchronized
    fun start() {
        running = true
        if (inputThread == null) {
            inputThread = Thread(::inputLoop, "padbridge-input").apply {
                isDaemon = true
                start()
            }
        }
        if (cameraThread == null) {
            cameraThread = Thread({ sendLoop(cameraOut, Channel.CAMERA) }, "padbridge-camera-out").apply {
                isDaemon = true
                start()
            }
        }
        if (mirrorThread == null) {
            mirrorThread = Thread({ sendLoop(mirrorOut, Channel.MIRROR) }, "padbridge-mirror-out").apply {
                isDaemon = true
                start()
            }
        }
        if (thread?.isAlive == true) return
        thread = Thread(::loop, "padbridge-connection").apply {
            isDaemon = true
            start()
        }
    }

    /** Asks the loop to send `bye` and stop; returns immediately. */
    @Synchronized
    fun stop() {
        running = false
    }

    /** Thread-safe: end any wait between attempts, because something changed (new key, network). */
    fun retryNow() {
        retry = true
    }

    /** Thread-safe: end the session, if any, and ask [attempts] again: the user chose something else. */
    fun replan() {
        replan = true
        retry = true
    }

    @Volatile private var retry = false
    @Volatile private var replan = false

    fun join(timeoutMs: Long) = thread?.join(timeoutMs)

    private fun loop() {
        while (running) {
            replan = false
            val next = attempts()
            val delay = when {
                next == null -> {
                    listener(ConnectionState.NotPaired)
                    retryDelayMs
                }
                next.isEmpty() -> {
                    listener(ConnectionState.Idle)
                    retryDelayMs
                }
                else -> attempt(next)
            }
            failures = if (sessionStarted) 0 else failures + 1
            sleepWhileRunning(if (failures > IDLE_AFTER_FAILURES && idle()) maxOf(delay, idleRetryDelayMs) else delay)
        }
    }

    /** Works through [attempts] until one gives a session; returns how long to wait before retrying. */
    private fun attempt(attempts: List<Attempt>): Long {
        listener(ConnectionState.Connecting)
        sessionStarted = false
        var problem: Exception? = null
        var refused: ConnectionState.AuthFailed? = null
        val done = mutableSetOf<String>() // PCs that answered and said no
        for (next in attempts) {
            if (!running || replan) break
            val pcs = next.pcs.filter { it.keyId !in done }
            if (pcs.isEmpty()) continue
            val route = next.route
            chosen = null
            answered = false
            try {
                route.open(if (route.address != null) lanConnectTimeoutMs else handshakeTimeoutMs).use { socket ->
                    val reason = runSession(socket, pcs, route.address)
                    listener(ConnectionState.Disconnected(reason))
                }
                return if (usbReady) 0 else retryDelayMs
            } catch (e: Exception) {
                if (e !is IOException && e !is ProtocolException) throw e
                if (sessionStarted) {
                    listener(ConnectionState.Disconnected(e.message ?: e.javaClass.simpleName))
                    return retryDelayMs
                }
                if (e is ProtocolException) {
                    val sure = route.address != null || identified
                    if (sure) chosen?.let { done += it.keyId }
                    // A PC that does not say who it is may be another one. The wanted PC can still
                    // answer over Wi-Fi, and the cable must not interrupt it there.
                    else usbBrokenAt = System.nanoTime()
                    if (e.code == "auth_failed") {
                        refused = refused ?: ConnectionState.AuthFailed(e.detail, chosen?.keyId)
                        olderPcTurn++
                    }
                } else if (route.address == null && answered && e !is UnknownPcException) {
                    // Without an answer there is only a cable: its PC's program stopped or crashed.
                    usbBrokenAt = System.nanoTime()
                }
                // USB is refused whenever no cable is in, so any other problem says more.
                if (problem == null || problem is java.net.ConnectException) problem = e
            }
        }
        if (refused != null) {
            listener(refused)
            return authRetryDelayMs
        }
        val reason = if (problem == null || problem is java.net.ConnectException) "host not running" else problem.message
        listener(ConnectionState.Disconnected(reason ?: "cannot reach the PC"))
        return retryDelayMs
    }

    /** The PC whose key the current attempt uses, once the PC has said which one it is. */
    private var chosen: Credentials? = null
    /** Something spoke on the current route. */
    private var answered = false
    /** The PC on the current route said who it is. */
    private var identified = false
    /** PCs before protocol 1.8 do not say who they are, so their keys take turns. */
    private var olderPcTurn = 0

    private fun choose(challenge: JSONObject, pcs: List<Credentials>): Credentials {
        val id = ClientHandshake.hostId(challenge)
        identified = id != null
        pcs.firstOrNull { id != null && it.hostId == id }?.let { return it }
        val possible = if (id == null) pcs else pcs.filter { it.hostId == null }
        if (possible.isEmpty()) throw UnknownPcException()
        return possible[olderPcTurn % possible.size]
    }

    /** The current route got as far as a session, so its end is not a reason to try the next. */
    private var sessionStarted = false

    private fun runSession(socket: Socket, pcs: List<Credentials>, address: HostAddress?): String {
        sessionStarted = false
        val io = FrameIo(socket.getInputStream(), socket.getOutputStream())
        socket.soTimeout = handshakeTimeoutMs
        val challenge = io.receiveBlocking()
        answered = true
        val creds = choose(challenge, pcs).also { chosen = it }
        val hs = handshake(creds)
        io.send(hs.receiveChallenge(challenge))
        val session = hs.receiveWelcome(io.receiveBlocking())
        sessionStarted = true
        listener(ConnectionState.Connected(session, address = address))
        keyframeWanted.set(false)
        takeVolume()
        outgoingInput.clear()
        outgoingControl.clear()
        mirrorOut.clear(); cameraOut.clear()
        inputSeq.set(0)
        currentIo = io
        currentSocket = socket.takeIf { address != null }
        usbReady = false
        val probe = if (address != null) startUsbProbe(creds, session.hostId) else null
        try {
            return sessionLoop(io, session, socket, address)
        } finally {
            io.stopReader()
            probe?.interrupt()
            currentIo = null
            currentSocket = null
            outgoingInput.clear()
            mirrorOut.clear(); cameraOut.clear()
        }
    }

    /**
     * While on Wi-Fi, notice a cable to the same PC: it is faster and steadier, so the session
     * moves there. A cable to another PC changes nothing.
     */
    private fun startUsbProbe(creds: Credentials, hostId: String?): Thread? {
        val plan = attempts().orEmpty().firstOrNull { it.route.address == null && it.pcs.any { pc -> pc.keyId == creds.keyId } }
        val usb = plan?.route ?: return null
        val same: (JSONObject) -> Boolean = { challenge ->
            ClientHandshake.hostId(challenge) == hostId // both null for a PC before protocol 1.8
        }
        return Thread({
            try {
                while (!usbReady) {
                    Thread.sleep(usbProbeMs)
                    val brokenAt = usbBrokenAt
                    if (brokenAt != null && System.nanoTime() - brokenAt < USB_BROKEN_NS) continue
                    try {
                        usb.open(1_000).use { socket ->
                            socket.soTimeout = 2_000
                            val first = FrameIo(socket.getInputStream(), socket.getOutputStream()).receiveBlocking()
                            if (first.optString("type") == "challenge" && same(first)) usbReady = true
                        }
                    } catch (e: IOException) {
                        // No cable.
                    } catch (e: ProtocolException) {
                        // Something else listens there.
                    }
                }
            } catch (e: InterruptedException) {
                // The session ended.
            }
        }, "padbridge-usb-probe").apply {
            isDaemon = true
            start()
        }
    }

    @Volatile private var usbReady = false
    /** When USB last connected without giving a session, so that it cannot interrupt Wi-Fi again and again. */
    @Volatile private var usbBrokenAt: Long? = null
    private var failures = 0
    @Volatile private var currentSocket: Socket? = null

    /** Thread-safe: the local network is gone, so do not wait for the heartbeat to notice. */
    fun networkLost() {
        val socket = currentSocket ?: return
        Thread({ socket.closeQuietly() }, "padbridge-network-lost").apply { isDaemon = true }.start()
    }

    private fun sessionLoop(io: FrameIo, session: Session, socket: Socket, address: HostAddress?): String {
        var connected = ConnectionState.Connected(session, address = address)
        val hbNanos = session.heartbeatMs * 1_000_000L
        // Silence this long means the transport is dead (§5.2). The reader then closes the
        // socket, which also frees a thread stuck writing to it.
        socket.soTimeout = 5 * session.heartbeatMs
        io.startReader(socket)
        var lastPing = System.nanoTime()
        var sentGeometryEpoch: Long? = null
        var streamEpoch: Long? = null
        var lastKeyframeRequest = 0L
        var textTaps = 0
        val reassembler = Reassembler()
        val onVideo: (Frame) -> Unit = { frame ->
            reassembler.push(frame)?.let { unit -> video?.onAccessUnit(unit) }
        }
        while (running) {
            if (replan) {
                io.send(JSONObject().put("type", "bye").put("reason", "user"))
                return "disconnected"
            }
            // Moving would close the apps on the second screen, so that waits until it ends.
            if (usbReady && connected.secondScreen?.running != true) {
                io.send(JSONObject().put("type", "bye").put("reason", "restart"))
                return "moving to USB"
            }
            geometry()?.let { g ->
                val epoch = g.optLong("epoch")
                if (epoch != sentGeometryEpoch) {
                    io.send(g)
                    sentGeometryEpoch = epoch
                }
            }
            val epoch = streamEpoch
            if (epoch != null && System.nanoTime() - lastKeyframeRequest >= KEYFRAME_REQUEST_INTERVAL_NS &&
                keyframeWanted.getAndSet(false)
            ) {
                lastKeyframeRequest = System.nanoTime()
                io.send(JSONObject().put("type", "keyframe_request").put("stream_epoch", epoch).put("reason", "decoder_error"))
            }
            takeVolume()?.let { io.send(it) }
            while (true) io.send(outgoingControl.poll() ?: break)
            val messages = io.poll(onVideo) { pcm -> audio?.onPcm(pcm) }
            val now = System.nanoTime()
            for (message in messages) {
                when (message.optString("type")) {
                    "stream_config" -> {
                        val config = StreamConfig.fromMessage(message)
                        streamEpoch = config.streamEpoch
                        video?.onStreamConfig(config)
                        connected = connected.copy(stream = config)
                        listener(connected)
                    }
                    "ping" -> io.send(
                        JSONObject().put("type", "pong").put("t_us", now / 1000)
                            .put("echo_t_us", message.optLong("t_us")),
                    )
                    "pong" -> {
                        val echo = message.optLong("echo_t_us", 0)
                        val rtt = (now / 1000 - echo) / 1000.0
                        if (echo > 0 && rtt in 0.0..60_000.0) {
                            val smoothed = connected.rttMs?.let { 0.8 * it + 0.2 * rtt } ?: rtt
                            connected = connected.copy(rttMs = smoothed)
                            listener(connected)
                        }
                    }
                    "input_ack" -> {
                        val status = message.optString("status")
                        if (status != connected.inputStatus) {
                            connected = connected.copy(inputStatus = status)
                            listener(connected)
                        }
                    }
                    "text_focus" -> {
                        val focus = TextFocus.fromMessage(message, textTaps)
                        textTaps = focus?.tap ?: textTaps
                        connected = connected.copy(textFocus = focus)
                        listener(connected)
                    }
                    "displays" -> {
                        connected = connected.copy(displays = DisplayInfo.listFrom(message))
                        listener(connected)
                    }
                    "mirror_state" -> {
                        connected = connected.copy(mirror = MirrorStatus.fromMessage(message))
                        listener(connected)
                    }
                    "camera_state" -> {
                        connected = connected.copy(camera = MirrorStatus.fromMessage(message))
                        listener(connected)
                    }
                    "camera_wanted" -> {
                        connected = connected.copy(cameraWanted = message.optBoolean("wanted"))
                        listener(connected)
                    }
                    "camera_keyframe_request" -> onCameraKeyframeRequest()
                    "mirror_keyframe_request" -> onMirrorKeyframeRequest()
                    "second_screen_state" -> {
                        val next = SecondScreenStatus.fromMessage(message)
                        // Keep the display id for later messages of the same run that omit it.
                        val keep = next.androidDisplay ?: connected.secondScreen?.androidDisplay?.takeIf { next.running }
                        connected = connected.copy(secondScreen = next.copy(androidDisplay = keep))
                        listener(connected)
                    }
                    "tablet_audio_state" -> {
                        connected = connected.copy(tabletAudio = TabletAudioStatus.fromMessage(message))
                        listener(connected)
                    }
                    "audio_outputs" -> {
                        connected = connected.copy(soundOutputs = SoundOutput.listFrom(message))
                        listener(connected)
                    }
                    "volume_state" -> {
                        connected = connected.copy(volume = VolumeState.fromMessage(message))
                        listener(connected)
                    }
                    "status" -> {
                        connected = connected.copy(hostStatus = HostStatus.fromMessage(message))
                        listener(connected)
                    }
                    "bye" -> {
                        if (message.optString("reason") == "user") onHostDisconnect()
                        return "host bye (${message.optString("reason", "unspecified")})"
                    }
                    "error" -> if (message.optBoolean("fatal")) {
                        return "host error ${message.optString("code")}"
                    }
                }
            }
            if (now - lastPing >= hbNanos) {
                io.send(JSONObject().put("type", "ping").put("t_us", now / 1000))
                lastPing = now
            }
        }
        io.send(JSONObject().put("type", "bye").put("reason", "user"))
        return "stopped"
    }

    private companion object {
        /** How long to wait for a frame before looking for geometry changes and requests to send. */
        const val POLL_MS = 50L
        const val READ_AHEAD_FRAMES = 64
        const val IDLE_AFTER_FAILURES = 60
        const val USB_BROKEN_NS = 600_000_000_000L
        const val MAX_PENDING_INPUT = 256
        const val KEYFRAME_REQUEST_INTERVAL_NS = 500_000_000L
    }

    private fun sleepWhileRunning(ms: Long) {
        val end = System.nanoTime() + ms * 1_000_000
        while (running && !retry && System.nanoTime() < end) Thread.sleep(50)
        retry = false
    }

    internal class FrameIo(private val input: InputStream, private val output: OutputStream) {
        private val decoder = FrameDecoder()
        private val pending = ArrayDeque<Frame>()
        private val buf = ByteArray(65_536)
        private val received = LinkedBlockingQueue<Received>(READ_AHEAD_FRAMES)
        private var reader: Thread? = null
        @Volatile private var failure: Exception? = null

        private class Received(val frame: Frame?)

        @Synchronized
        fun send(message: JSONObject) {
            output.write(Framing.encode(Messages.encode(message)))
            output.flush()
        }

        @Synchronized
        fun sendFrame(frame: Frame) {
            output.write(Framing.encode(frame))
            output.flush()
        }

        /** Blocks until one message arrives (bounded by the socket timeout). */
        fun receiveBlocking(): JSONObject {
            while (pending.isEmpty()) read()
            return Messages.decode(pending.removeFirst())
        }

        /** From now on a thread of its own reads the socket; [poll] returns what it received. */
        fun startReader(socket: Socket) {
            reader = Thread({
                try {
                    while (true) {
                        while (pending.isNotEmpty()) received.put(Received(frame = pending.removeFirst()))
                        read()
                    }
                } catch (e: InterruptedException) {
                    // The session ended first.
                } catch (e: Exception) {
                    socket.closeQuietly()
                    failure = if (e is SocketTimeoutException) IOException("heartbeat timeout") else e
                    received.offer(Received(frame = null)) // wakes poll; a full queue wakes it anyway
                }
            }, "padbridge-read").apply {
                isDaemon = true
                start()
            }
        }

        fun stopReader() = reader?.interrupt()

        /**
         * Handles what arrived, waiting up to [POLL_MS] for the first frame: returns the
         * control and input messages; video and audio go to the callbacks. Throws once the
         * connection failed and everything received before that was handled.
         */
        fun poll(onVideo: (Frame) -> Unit = {}, onAudio: (ByteArray) -> Unit = {}): List<JSONObject> {
            val frames = ArrayDeque<Frame>()
            var next = received.poll(POLL_MS, TimeUnit.MILLISECONDS)
            while (next != null && frames.size < READ_AHEAD_FRAMES) {
                next.frame?.let(frames::add)
                next = received.poll()
            }
            next?.frame?.let(frames::add)
            if (frames.isEmpty() && received.isEmpty()) failure?.let { throw it }
            val out = mutableListOf<JSONObject>()
            for (frame in frames) {
                if (frame.channel == Channel.VIDEO) {
                    onVideo(frame)
                    continue
                }
                if (frame.channel == Channel.AUDIO) {
                    onAudio(frame.payload)
                    continue
                }
                try {
                    out += Messages.decode(frame)
                } catch (e: ProtocolException) {
                    if (e.fatal) throw e
                    send(e.toMessage())
                }
            }
            return out
        }

        private fun read() {
            val n = input.read(buf)
            if (n < 0) throw IOException("host closed the connection")
            pending.addAll(decoder.feed(buf, 0, n))
        }
    }
}

internal fun Socket.closeQuietly() {
    try {
        close()
    } catch (e: IOException) {
        // Already gone.
    }
}
