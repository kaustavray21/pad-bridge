package local.padbridge.client.protocol

import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.net.InetSocketAddress
import java.net.Socket
import java.net.SocketTimeoutException
import org.json.JSONObject

class Credentials(val keyId: String, val key: ByteArray)

sealed interface ConnectionState {
    data object NotPaired : ConnectionState
    data object Connecting : ConnectionState
    data class Connected(
        val session: Session,
        val hostStatus: HostStatus? = null,
        val rttMs: Double? = null,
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
) {
    @Volatile private var running = false
    private var thread: Thread? = null

    @Synchronized
    fun start() {
        running = true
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
        var connected = ConnectionState.Connected(session)
        listener(connected)

        val hbNanos = session.heartbeatMs * 1_000_000L
        socket.soTimeout = session.heartbeatMs
        var lastRx = System.nanoTime()
        var lastPing = lastRx
        while (running) {
            val messages = io.poll()
            val now = System.nanoTime()
            if (messages != null) lastRx = now
            for (message in messages.orEmpty()) {
                when (message.optString("type")) {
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

    private fun sleepWhileRunning(ms: Long) {
        val end = System.nanoTime() + ms * 1_000_000
        while (running && System.nanoTime() < end) Thread.sleep(50)
    }

    private class FrameIo(private val input: InputStream, private val output: OutputStream) {
        private val decoder = FrameDecoder()
        private val pending = ArrayDeque<Frame>()
        private val buf = ByteArray(65_536)

        fun send(message: JSONObject) {
            output.write(Framing.encode(Messages.encode(message)))
            output.flush()
        }

        /** Blocks until one message arrives (bounded by the socket timeout). */
        fun receiveBlocking(): JSONObject {
            while (pending.isEmpty()) read()
            return Messages.decode(pending.removeFirst())
        }

        /** Returns decoded messages, or null if nothing arrived before the socket timeout. */
        fun poll(): List<JSONObject>? {
            try {
                read()
            } catch (e: SocketTimeoutException) {
                return null
            }
            val out = mutableListOf<JSONObject>()
            while (pending.isNotEmpty()) {
                try {
                    out += Messages.decode(pending.removeFirst())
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
