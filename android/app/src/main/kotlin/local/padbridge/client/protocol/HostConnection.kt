package local.padbridge.client.protocol

import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.net.InetSocketAddress
import java.net.Socket
import java.net.SocketTimeoutException
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicLong
import org.json.JSONObject

class Credentials(val keyId: String, val key: ByteArray)

sealed interface ConnectionState {
    data object NotPaired : ConnectionState
    data object Connecting : ConnectionState
    data class Connected(
        val session: Session,
        val hostStatus: HostStatus? = null,
        val rttMs: Double? = null,
        val stream: StreamConfig? = null,
        /** Status of the latest input_ack (accepted, not_ready, stale_geometry, ...). */
        val inputStatus: String? = null,
        /** The PC's output volume (protocol 1.2, control.volume), once the host reports it. */
        val volume: VolumeState? = null,
        /** PC displays the tablet can mirror to (protocol 1.3, video.mirror). */
        val displays: List<DisplayInfo> = emptyList(),
        /** The PC's mirror viewer, while a mirror runs or just ended. */
        val mirror: MirrorStatus? = null,
        /** The PC's sound outputs (protocol 1.4, audio.outputs). */
        val soundOutputs: List<SoundOutput> = emptyList(),
        /** The second screen on a PC display (protocol 1.5), while it runs or just ended. */
        val secondScreen: SecondScreenStatus? = null,
        /** Where the tablet's own sound plays (protocol 1.5). */
        val tabletAudio: TabletAudioStatus = TabletAudioStatus(),
    ) : ConnectionState
    data class Disconnected(val reason: String) : ConnectionState
    data class AuthFailed(val detail: String) : ConnectionState
}

/**
 * Client connection loop over the adb reverse port (PROTOCOL.md §1, §5): connect, handshake,
 * answer and send heartbeats, and reconnect after any failure. All socket I/O happens on one
 * background thread; [listener] is called from that thread.
 */
class HostConnection(
    private val credentials: () -> Credentials?,
    private val handshake: (Credentials) -> ClientHandshake,
    private val listener: (ConnectionState) -> Unit,
    private val host: String = "127.0.0.1",
    private val port: Int = ProtocolVersion.DEFAULT_PORT,
    private val retryDelayMs: Long = 1_000,
    private val authRetryDelayMs: Long = 15_000,
    private val handshakeTimeoutMs: Int = 5_000,
    /** Current geometry message (with its epoch), or null until the surface is laid out. */
    private val geometry: () -> JSONObject? = { null },
    private val video: VideoSink? = null,
    private val audio: AudioSink? = null,
    /** The host asks the mirror encoder for a keyframe (§7.5); called on the connection thread. */
    private val onMirrorKeyframeRequest: () -> Unit = {},
) {
    private val mirrorOut = MirrorQueue()
    private var mirrorThread: Thread? = null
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

    private fun mirrorLoop() {
        while (true) {
            val item = try {
                mirrorOut.take()
            } catch (e: InterruptedException) {
                return
            }
            val io = currentIo ?: continue
            try {
                when (item) {
                    is MirrorQueue.Item.Control -> io.send(item.message)
                    // One chunk at a time, so input and control frames can go in between (§2.1).
                    is MirrorQueue.Item.Unit -> Chunker.chunk(item.unit).forEach(io::sendFrame)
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
        if (mirrorThread == null) {
            mirrorThread = Thread(::mirrorLoop, "padbridge-mirror-out").apply {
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

    fun join(timeoutMs: Long) = thread?.join(timeoutMs)

    private fun loop() {
        while (running) {
            val creds = credentials()
            val delay = if (creds == null) {
                listener(ConnectionState.NotPaired)
                retryDelayMs
            } else {
                attempt(creds)
            }
            sleepWhileRunning(delay)
        }
    }

    private fun attempt(creds: Credentials): Long {
        listener(ConnectionState.Connecting)
        return try {
            Socket().use { socket ->
                socket.connect(InetSocketAddress(host, port), handshakeTimeoutMs)
                socket.tcpNoDelay = true
                val reason = runSession(socket, creds)
                listener(ConnectionState.Disconnected(reason))
            }
            retryDelayMs
        } catch (e: ProtocolException) {
            if (e.code == "auth_failed") {
                listener(ConnectionState.AuthFailed(e.detail))
                authRetryDelayMs
            } else {
                listener(ConnectionState.Disconnected(e.message ?: e.code))
                retryDelayMs
            }
        } catch (e: java.net.ConnectException) {
            listener(ConnectionState.Disconnected("host not running"))
            retryDelayMs
        } catch (e: IOException) {
            listener(ConnectionState.Disconnected(e.message ?: e.javaClass.simpleName))
            retryDelayMs
        }
    }

    private fun runSession(socket: Socket, creds: Credentials): String {
        val io = FrameIo(socket.getInputStream(), socket.getOutputStream())
        socket.soTimeout = handshakeTimeoutMs
        val hs = handshake(creds)
        io.send(hs.receiveChallenge(io.receiveBlocking()))
        val session = hs.receiveWelcome(io.receiveBlocking())
        listener(ConnectionState.Connected(session))
        keyframeWanted.set(false)
        takeVolume()
        outgoingInput.clear()
        outgoingControl.clear()
        mirrorOut.clear()
        inputSeq.set(0)
        currentIo = io
        try {
            return sessionLoop(io, session, socket)
        } finally {
            currentIo = null
            outgoingInput.clear()
            mirrorOut.clear()
        }
    }

    private fun sessionLoop(io: FrameIo, session: Session, socket: Socket): String {
        var connected = ConnectionState.Connected(session)
        val hbNanos = session.heartbeatMs * 1_000_000L
        // Short reads so geometry changes and keyframe requests go out promptly.
        socket.soTimeout = minOf(session.heartbeatMs, POLL_MS)
        var lastRx = System.nanoTime()
        var lastPing = lastRx
        var sentGeometryEpoch: Long? = null
        var streamEpoch: Long? = null
        var lastKeyframeRequest = 0L
        val reassembler = Reassembler()
        val onVideo: (Frame) -> Unit = { frame ->
            reassembler.push(frame)?.let { unit -> video?.onAccessUnit(unit) }
        }
        while (running) {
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
            if (messages != null) lastRx = now
            for (message in messages.orEmpty()) {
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
                    "displays" -> {
                        connected = connected.copy(displays = DisplayInfo.listFrom(message))
                        listener(connected)
                    }
                    "mirror_state" -> {
                        connected = connected.copy(mirror = MirrorStatus.fromMessage(message))
                        listener(connected)
                    }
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
                    "bye" -> return "host bye (${message.optString("reason", "unspecified")})"
                    "error" -> if (message.optBoolean("fatal")) {
                        return "host error ${message.optString("code")}"
                    }
                }
            }
            if (now - lastRx > 5 * hbNanos) return "heartbeat timeout"
            if (now - lastPing >= hbNanos) {
                io.send(JSONObject().put("type", "ping").put("t_us", now / 1000))
                lastPing = now
            }
        }
        io.send(JSONObject().put("type", "bye").put("reason", "user"))
        return "stopped"
    }

    private companion object {
        const val POLL_MS = 50
        const val MAX_PENDING_INPUT = 256
        const val KEYFRAME_REQUEST_INTERVAL_NS = 500_000_000L
    }

    private fun sleepWhileRunning(ms: Long) {
        val end = System.nanoTime() + ms * 1_000_000
        while (running && System.nanoTime() < end) Thread.sleep(50)
    }

    private class FrameIo(private val input: InputStream, private val output: OutputStream) {
        private val decoder = FrameDecoder()
        private val pending = ArrayDeque<Frame>()
        private val buf = ByteArray(65_536)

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

        /**
         * Returns decoded control/input messages (video frames go to [onVideo]), or null if
         * nothing arrived before the socket timeout.
         */
        fun poll(onVideo: (Frame) -> Unit = {}, onAudio: (ByteArray) -> Unit = {}): List<JSONObject>? {
            try {
                read()
            } catch (e: SocketTimeoutException) {
                return null
            }
            val out = mutableListOf<JSONObject>()
            while (pending.isNotEmpty()) {
                val frame = pending.removeFirst()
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
