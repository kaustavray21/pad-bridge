package local.padbridge.client.protocol

import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.util.Base64
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit
import local.padbridge.client.protocol.Vectors.hex
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

class HostConnectionTest {
    private val key = hex(Vectors.framing.getJSONObject("handshake").getString("key_hex"))
    private val server = ServerSocket(0, 5, InetAddress.getLoopbackAddress()).apply { soTimeout = 10_000 }
    private val states = LinkedBlockingQueue<ConnectionState>()
    private var connection: HostConnection? = null

    @After
    fun tearDown() {
        connection?.stop()
        connection?.join(3_000)
        server.close()
        lanServer.close()
    }

    private val videoUnits = LinkedBlockingQueue<AccessUnit>()
    private val streamConfigs = LinkedBlockingQueue<StreamConfig>()
    private var geometryMessage: JSONObject? = null

    private val hostDisconnects = LinkedBlockingQueue<Unit>()
    private val mirrorKeyframes = LinkedBlockingQueue<Unit>()

    private fun connect(creds: Credentials?, routes: List<Route> = listOf(UsbRoute(server.localPort))) =
        connectTo { creds?.let { c -> routes.map { Attempt(it, listOf(c)) } } }

    private fun connectTo(attempts: () -> List<Attempt>?) = HostConnection(
        attempts = attempts,
        handshake = { c ->
            ClientHandshake(c.keyId, c.key, listOf("video.h264"), "test", ClientDevice("jvm", 34))
        },
        listener = { states.put(it) },
        retryDelayMs = 50,
        authRetryDelayMs = 50,
        usbProbeMs = 50,
        geometry = { geometryMessage },
        video = object : VideoSink {
            override fun onStreamConfig(config: StreamConfig) { streamConfigs.put(config) }
            override fun onAccessUnit(unit: AccessUnit) { videoUnits.put(unit) }
        },
        onHostDisconnect = { hostDisconnects.put(Unit) },
        onMirrorKeyframeRequest = { mirrorKeyframes.put(Unit) },
    ).also { connection = it; it.start() }

    private inline fun <reified T : ConnectionState> awaitState(timeoutMs: Long = 5_000): T {
        val deadline = System.nanoTime() + timeoutMs * 1_000_000
        while (System.nanoTime() < deadline) {
            val s = states.poll(100, TimeUnit.MILLISECONDS)
            if (s is T) return s
        }
        fail("no ${T::class.simpleName} state")
        throw AssertionError()
    }

    /** Minimal host: challenge, verify hello, welcome. Returns I/O helpers for the test. */
    private class FakeHostSide(val socket: Socket, key: ByteArray, acceptProof: Boolean = true, hostId: String? = null) {
        private val decoder = FrameDecoder()
        private val pending = ArrayDeque<Frame>()
        private val hostNonce = ByteArray(32) { 7 }

        init {
            socket.soTimeout = 5_000
            send(JSONObject().put("type", "challenge").put("host_nonce", Base64.getEncoder().encodeToString(hostNonce)).putOpt("host_id", hostId))
            val hello = recv()
            val auth = hello.getJSONObject("auth")
            val clientNonce = Base64.getDecoder().decode(auth.getString("client_nonce"))
            val ok = acceptProof &&
                Proofs.compute(key, Proofs.LABEL_HELLO, hostNonce, clientNonce) == auth.getString("proof")
            if (ok) {
                send(
                    JSONObject().put("type", "welcome")
                        .put("protocol", JSONObject().put("major", 1).put("minor", 0))
                        .put("session_id", "s-${socket.port}").put("host_version", "fake")
                        .put("capabilities", org.json.JSONArray(listOf("video.h264")))
                        .put("heartbeat_ms", 300) // silence of five of these ends the session, also on a busy machine
                        .put("auth", JSONObject().put("proof", Proofs.compute(key, Proofs.LABEL_WELCOME, hostNonce, clientNonce))),
                )
            } else {
                send(ProtocolException("auth_failed", "proof rejected").toMessage())
            }
        }

        fun send(m: JSONObject) {
            socket.getOutputStream().write(Framing.encode(Messages.encode(m)))
            socket.getOutputStream().flush()
        }

        fun recv(): JSONObject {
            val buf = ByteArray(65_536)
            while (pending.isEmpty()) {
                val n = socket.getInputStream().read(buf)
                if (n < 0) throw java.io.EOFException()
                pending.addAll(decoder.feed(buf, 0, n))
            }
            return Messages.decode(pending.removeFirst())
        }

        fun sendRaw(bytes: ByteArray) {
            socket.getOutputStream().write(bytes)
            socket.getOutputStream().flush()
        }

        private val mirror = Reassembler(Channel.MIRROR)

        /** Reads until a whole mirror access unit (channel 4) arrived; JSON frames are skipped. */
        fun recvMirrorUnit(): AccessUnit {
            val buf = ByteArray(65_536)
            while (true) {
                while (pending.isNotEmpty()) {
                    val f = pending.removeFirst()
                    if (f.channel == Channel.MIRROR) mirror.push(f)?.let { return it }
                }
                val n = socket.getInputStream().read(buf)
                if (n < 0) throw java.io.EOFException()
                pending.addAll(decoder.feed(buf, 0, n))
            }
        }

        fun recvType(type: String): JSONObject {
            while (true) recv().let { if (it.getString("type") == type) return it }
        }
    }

    @Test
    fun connectsAnswersPingsAndReconnectsAfterHostBye() {
        connect(Credentials("pad-01", key))
        val first = FakeHostSide(server.accept(), key)
        val connected = awaitState<ConnectionState.Connected>()
        assertEquals(300, connected.session.heartbeatMs)

        first.send(JSONObject().put("type", "ping").put("t_us", 99))
        assertEquals(99L, first.recvType("pong").getLong("echo_t_us"))
        assertTrue(first.recvType("ping").getLong("t_us") > 0) // client heartbeat

        first.send(JSONObject().put("type", "bye").put("reason", "restart"))
        assertEquals("host bye (restart)", awaitState<ConnectionState.Disconnected>().reason)

        FakeHostSide(server.accept(), key) // client comes back on its own
        awaitState<ConnectionState.Connected>()
    }

    @Test
    fun hostStatusAndRttReachTheListener() {
        connect(Credentials("pad-01", key))
        val host = FakeHostSide(server.accept(), key)
        awaitState<ConnectionState.Connected>()
        host.send(
            JSONObject().put("type", "status").put(
                "components",
                JSONObject()
                    .put("display", JSONObject().put("state", "unavailable").put("detail", "P1.6"))
                    .put("capture", JSONObject().put("state", "ok"))
                    .put("encoder", JSONObject().put("state", "ok").put("name", "vah264enc"))
                    .put("input", JSONObject().put("state", "failed")),
            ),
        )
        val withStatus = generateSequence { awaitState<ConnectionState.Connected>() }
            .first { it.hostStatus != null }
        assertEquals("vah264enc", withStatus.hostStatus!!.components.getValue("encoder").name)
        assertEquals("failed", withStatus.hostStatus!!.components.getValue("input").state)

        val ping = host.recvType("ping") // client heartbeat; echo it back as the host would
        host.send(JSONObject().put("type", "pong").put("t_us", 1).put("echo_t_us", ping.getLong("t_us")))
        val withRtt = generateSequence { awaitState<ConnectionState.Connected>() }.first { it.rttMs != null }
        assertTrue(withRtt.rttMs!! >= 0.0)
        assertEquals(withStatus.hostStatus, withRtt.hostStatus) // status survives RTT updates
    }

    @Test
    fun geometryThenStreamConfigThenVideoReachesSinkAndKeyframeRequestsAreSent() {
        geometryMessage = Geometry(2408, 1720, Box(0, 183, 2408, 1354), 90, 360).toMessage(1)
        val conn = connect(Credentials("pad-01", key))
        val host = FakeHostSide(server.accept(), key)
        val geometry = host.recvType("geometry")
        assertEquals(1354, geometry.getJSONObject("content_rect").getInt("h"))
        host.send(
            JSONObject().put("type", "stream_config").put("stream_epoch", 1).put("codec", "h264")
                .put("width", 1280).put("height", 720).put("fps", 30).put("encoder", "vah264enc"),
        )
        assertEquals(1280, streamConfigs.poll(5, TimeUnit.SECONDS)!!.width)
        // Shared vector "delta_three_chunks": three video frames forming one access unit.
        val vec = org.json.JSONObject(java.io.File(Vectors.root, "protocol/test-vectors/v1/video.json").readText())
            .getJSONArray("access_units").getJSONObject(1)
        val frames = vec.getJSONArray("frames_hex")
        for (i in 0 until frames.length()) host.sendRaw(hex(frames.getString(i)))
        val unit = videoUnits.poll(5, TimeUnit.SECONDS)!!
        assertEquals(100, unit.data.size)
        assertEquals(2L, unit.streamEpoch)

        conn.requestKeyframe()
        assertEquals(1L, host.recvType("keyframe_request").getLong("stream_epoch"))

        // A new geometry epoch (rotation) is sent once.
        geometryMessage = Geometry(2408, 1720, Box(0, 183, 2408, 1354), 270, 360).toMessage(2)
        assertEquals(270, host.recvType("geometry").getInt("device_rotation"))
    }

    @Test
    fun inputIsSentWithIncreasingSeqAndAckStatusReachesListener() {
        val conn = connect(Credentials("pad-01", key))
        val host = FakeHostSide(server.accept(), key)
        awaitState<ConnectionState.Connected>()
        fun touch(action: String) = JSONObject().put("type", "touch").put("t_us", 1).put("epoch", 1)
            .put("contacts", org.json.JSONArray().put(JSONObject().put("id", 0).put("action", action).put("x", 0.5).put("y", 0.5)))
        conn.sendInput(touch("down"))
        conn.sendInput(touch("up"))
        val first = host.recvType("touch")
        val second = host.recvType("touch")
        assertEquals(1L, first.getLong("seq"))
        assertEquals(2L, second.getLong("seq"))
        assertEquals("up", second.getJSONArray("contacts").getJSONObject(0).getString("action"))
        host.send(JSONObject().put("type", "input_ack").put("up_to_seq", 2).put("status", "accepted")
            .put("host_latency_us", 150).put("dropped", 0))
        val acked = generateSequence { awaitState<ConnectionState.Connected>() }.first { it.inputStatus != null }
        assertEquals("accepted", acked.inputStatus)
    }

    @Test
    fun touchUpSurvivesAFullInputQueue() {
        val conn = connect(Credentials("pad-01", key))
        val host = FakeHostSide(server.accept(), key)
        awaitState<ConnectionState.Connected>()
        fun touch(action: String) = JSONObject().put("type", "touch").put("t_us", 1).put("epoch", 1)
            .put("contacts", org.json.JSONArray().put(JSONObject().put("id", 0).put("action", action).put("x", 0.5).put("y", 0.5)))
        val moves = List(30_000) { touch("move") }
        val up = touch("up")
        val keepAlive = Thread {
            try {
                while (true) {
                    host.send(JSONObject().put("type", "ping").put("t_us", 1))
                    Thread.sleep(50)
                }
            } catch (e: InterruptedException) {
                // test finished
            } catch (e: java.io.IOException) {
                // socket closed
            }
        }.apply { start() }
        try {
            moves.forEach(conn::sendInput) // far faster than the writer: the queue fills
            conn.sendInput(up)
            val deadline = System.nanoTime() + 10_000_000_000L
            var released = false
            while (!released && System.nanoTime() < deadline) {
                val message = host.recv()
                released = message.optString("type") == "touch" &&
                    message.getJSONArray("contacts").getJSONObject(0).getString("action") == "up"
            }
            assertTrue("touch up was dropped", released)
        } finally {
            keepAlive.interrupt()
        }
    }

    @Test
    fun stopSendsByeToHost() {
        val conn = connect(Credentials("pad-01", key))
        val host = FakeHostSide(server.accept(), key)
        awaitState<ConnectionState.Connected>()
        conn.stop()
        assertEquals("user", host.recvType("bye").getString("reason"))
    }

    @Test
    fun silentHostTimesOut() {
        connect(Credentials("pad-01", key))
        FakeHostSide(server.accept(), key) // never sends heartbeats or replies
        assertEquals("heartbeat timeout", awaitState<ConnectionState.Disconnected>().reason)
    }

    @Test
    fun rejectedProofReportsAuthFailed() {
        connect(Credentials("pad-01", key))
        FakeHostSide(server.accept(), key, acceptProof = false)
        assertEquals("proof rejected", awaitState<ConnectionState.AuthFailed>().detail)
    }

    @Test
    fun missingCredentialsReportNotPaired() {
        connect(null)
        awaitState<ConnectionState.NotPaired>()
    }

    @Test
    fun noListenerReportsDisconnectedAndRetries() {
        server.close()
        connect(Credentials("pad-01", key))
        assertEquals("host not running", awaitState<ConnectionState.Disconnected>().reason)
        awaitState<ConnectionState.Connecting>()
    }

    private val lanServer by lazy { TestTls.server("pc").apply { soTimeout = 10_000 } }
    private val lanAddress get() = HostAddress("127.0.0.1", lanServer.localPort)

    @Test
    fun usbIsUsedWhenBothRoutesWork() {
        val lan = LanRoute(lanAddress, TestTls.fingerprint("pc"))
        connect(Credentials("pad-01", key), listOf(UsbRoute(server.localPort), lan))
        FakeHostSide(server.accept(), key)
        assertEquals(false, awaitState<ConnectionState.Connected>().wireless)
    }

    @Test
    fun aSessionRunsOverTlsWhenThereIsNoCable() {
        val refused = server.localPort.also { server.close() }
        val conn = connect(Credentials("pad-01", key), listOf(UsbRoute(refused), LanRoute(lanAddress, TestTls.fingerprint("pc"))))
        val host = FakeHostSide(lanServer.accept(), key)
        assertEquals(true, awaitState<ConnectionState.Connected>().wireless)
        host.send(JSONObject().put("type", "ping").put("t_us", 99))
        assertEquals(99L, host.recvType("pong").getLong("echo_t_us"))
        conn.stop()
        assertEquals("user", host.recvType("bye").getString("reason"))
    }

    @Test
    fun aCableWaitsUntilTheSecondScreenEnds() {
        val port = server.localPort.also { server.close() }
        connect(Credentials("pad-01", key), listOf(UsbRoute(port), LanRoute(lanAddress, TestTls.fingerprint("pc"))))
        val wifi = FakeHostSide(lanServer.accept(), key)
        awaitState<ConnectionState.Connected>()
        fun secondScreen(state: String) =
            wifi.send(JSONObject().put("type", "second_screen_state").put("state", state).put("display", "HDMI-1"))
        secondScreen("showing")
        assertEquals(true, generateSequence { awaitState<ConnectionState.Connected>() }.first { it.secondScreen != null }.wireless)
        ServerSocket(port, 5, InetAddress.getLoopbackAddress()).use { usb ->
            val challenge = JSONObject().put("type", "challenge").put("host_nonce", Base64.getEncoder().encodeToString(ByteArray(32)))
            usb.accept().use { it.getOutputStream().write(Framing.encode(Messages.encode(challenge))); it.getInputStream().read() }
            Thread.sleep(200) // the cable is known by now
            wifi.send(JSONObject().put("type", "ping").put("t_us", 7))
            val answer = generateSequence { wifi.recv().getString("type") }.first { it == "pong" || it == "bye" }
            assertEquals("pong", answer)
            secondScreen("stopped")
            assertEquals("restart", wifi.recvType("bye").getString("reason"))
        }
    }

    @Test
    fun aCableTakesOverFromWifi() {
        val port = server.localPort.also { server.close() }
        connect(Credentials("pad-01", key), listOf(UsbRoute(port), LanRoute(lanAddress, TestTls.fingerprint("pc"))))
        val wifi = FakeHostSide(lanServer.accept(), key)
        assertEquals(true, awaitState<ConnectionState.Connected>().wireless)
        ServerSocket(port, 5, InetAddress.getLoopbackAddress()).use { usb ->
            val challenge = JSONObject().put("type", "challenge").put("host_nonce", Base64.getEncoder().encodeToString(ByteArray(32)))
            usb.accept().use { it.getOutputStream().write(Framing.encode(Messages.encode(challenge))); it.getInputStream().read() }
            assertEquals("restart", wifi.recvType("bye").getString("reason"))
            wifi.socket.close()
            FakeHostSide(usb.accept(), key)
            assertEquals(false, generateSequence { awaitState<ConnectionState.Connected>() }.first { !it.wireless }.wireless)
        }
    }

    @Test
    fun aLostNetworkEndsTheSessionAtOnceAndItComesBack() {
        val port = server.localPort.also { server.close() }
        val conn = connect(Credentials("pad-01", key), listOf(UsbRoute(port), LanRoute(lanAddress, TestTls.fingerprint("pc"))))
        val first = FakeHostSide(lanServer.accept(), key)
        awaitState<ConnectionState.Connected>()
        conn.networkLost()
        first.socket.close()
        awaitState<ConnectionState.Disconnected>()
        FakeHostSide(lanServer.accept(), key)
        assertEquals(true, awaitState<ConnectionState.Connected>().wireless)
    }

    @Test
    fun anotherCertificateIsRefusedBeforeAnythingIsSent() {
        val refused = server.localPort.also { server.close() }
        connect(Credentials("pad-01", key), listOf(UsbRoute(refused), LanRoute(lanAddress, TestTls.fingerprint("other"))))
        val socket = lanServer.accept()
        val received = try {
            socket.getInputStream().read()
        } catch (e: java.io.IOException) {
            -1
        }
        assertEquals(-1, received)
        assertTrue(awaitState<ConnectionState.Disconnected>().reason.contains("not the PC you paired with"))
    }

    private val otherKey = ByteArray(32) { 9 }
    private val desk = Credentials("pad-desk", key, hostId = "d".repeat(16))
    private val laptop = Credentials("pad-laptop", otherKey, hostId = "a".repeat(16))

    @Test
    fun theCableSaysWhichPcItIsSoTheRightKeyIsUsedAtOnce() {
        connectTo { listOf(Attempt(UsbRoute(server.localPort), listOf(laptop, desk))) }
        FakeHostSide(server.accept(), key, hostId = desk.hostId)
        val session = awaitState<ConnectionState.Connected>().session
        assertEquals("pad-desk" to desk.hostId, session.keyId to session.hostId)
    }

    @Test
    fun olderPcsDoNotSayWhoTheyAreSoKeysTakeTurns() {
        connectTo { listOf(Attempt(UsbRoute(server.localPort), listOf(laptop, desk))) }
        FakeHostSide(server.accept(), key) // refuses the laptop's key
        assertEquals("pad-laptop", awaitState<ConnectionState.AuthFailed>().keyId)
        FakeHostSide(server.accept(), key)
        assertEquals("pad-desk", awaitState<ConnectionState.Connected>().session.keyId)
    }

    @Test
    fun aCableToAnUnknownPcDoesNotStopWifi() {
        val lan = LanRoute(lanAddress, TestTls.fingerprint("pc"))
        connectTo { listOf(Attempt(UsbRoute(server.localPort), listOf(desk)), Attempt(lan, listOf(desk))) }
        server.accept().use { usb ->
            val challenge = JSONObject().put("type", "challenge").put("host_id", "e".repeat(16))
                .put("host_nonce", Base64.getEncoder().encodeToString(ByteArray(32)))
            usb.getOutputStream().write(Framing.encode(Messages.encode(challenge)))
            val sent = try { usb.getInputStream().read() } catch (e: java.io.IOException) { -1 }
            assertEquals("no key may be used", -1, sent)
        }
        val wifi = FakeHostSide(lanServer.accept(), key, hostId = desk.hostId)
        assertEquals(true, awaitState<ConnectionState.Connected>().wireless)
        // The probe sees the same stranger again and must leave the session alone.
        server.accept().use { usb ->
            val challenge = JSONObject().put("type", "challenge").put("host_id", "e".repeat(16))
                .put("host_nonce", Base64.getEncoder().encodeToString(ByteArray(32)))
            usb.getOutputStream().write(Framing.encode(Messages.encode(challenge)))
        }
        wifi.send(JSONObject().put("type", "ping").put("t_us", 7))
        assertEquals("pong", wifi.recvType("pong").getString("type"))
        assertTrue(states.none { it is ConnectionState.Disconnected })
    }

    /** With `adb reverse`, a cable accepts connections even when no program on the PC listens. */
    @Test
    fun aCableWhosePcProgramCrashedIsUsedAgainOnceItRuns() {
        val lan = LanRoute(lanAddress, TestTls.fingerprint("pc"))
        connectTo { listOf(Attempt(UsbRoute(server.localPort), listOf(desk)), Attempt(lan, listOf(desk))) }
        server.accept().close() // nobody behind the cable
        val wifi = FakeHostSide(lanServer.accept(), key, hostId = desk.hostId)
        assertEquals(true, awaitState<ConnectionState.Connected>().wireless)
        server.accept().use { usb ->
            val challenge = JSONObject().put("type", "challenge").put("host_id", desk.hostId)
                .put("host_nonce", Base64.getEncoder().encodeToString(ByteArray(32)))
            usb.getOutputStream().write(Framing.encode(Messages.encode(challenge)))
            assertEquals("restart", wifi.recvType("bye").getString("reason"))
        }
    }

    @Test
    fun aTextBoxReachesTheListenerAndTypingGoesOutInOrder() {
        val conn = connect(Credentials("pad-01", key))
        val host = FakeHostSide(server.accept(), key)
        awaitState<ConnectionState.Connected>()
        val rect = JSONObject().put("x", 0.5).put("y", 0.25).put("w", 0.1).put("h", 0.05)
        fun focus(tapped: Boolean) = JSONObject().put("type", "text_focus").put("active", true).put("tapped", tapped).put("rect", rect)
        fun next(wanted: (TextFocus?) -> Boolean) =
            generateSequence { awaitState<ConnectionState.Connected>() }.first { wanted(it.textFocus) }.textFocus
        host.send(focus(tapped = true))
        assertEquals(TextFocus(0.5, 0.25, 0.1, 0.05, 1), next { it != null })
        host.send(focus(tapped = false).put("rect", JSONObject(rect.toString()).put("y", 0.3)))
        assertEquals(1, next { it?.y == 0.3 }?.tap) // the cursor moved; nobody tapped
        host.send(JSONObject().put("type", "text_focus").put("active", false))
        next { it == null }
        host.send(focus(tapped = true))
        assertEquals(2, next { it != null }?.tap)

        conn.typeText("a")
        conn.typeKey(0xFF08)
        conn.typeText("B")
        assertEquals("a", host.recvType("text").getString("text"))
        val keys = List(2) { host.recvType("key") }
        assertEquals(listOf(true, false), keys.map { it.getBoolean("pressed") })
        assertEquals(listOf(0xFF08, 0xFF08), keys.map { it.getInt("keysym") })
        val last = host.recvType("text")
        assertEquals("B" to 4, last.getString("text") to last.getInt("seq"))
    }

    /** A PC before protocol 1.8 does not say that it is another one. */
    @Test
    fun aCableToAnOlderOtherPcNeitherBlocksNorInterruptsWifi() {
        val lan = LanRoute(lanAddress, TestTls.fingerprint("pc"))
        connectTo { listOf(Attempt(UsbRoute(server.localPort), listOf(desk)), Attempt(lan, listOf(desk))) }
        FakeHostSide(server.accept(), otherKey) // refuses the key, as it is for another PC
        val wifi = FakeHostSide(lanServer.accept(), key, hostId = desk.hostId)
        assertEquals(true, awaitState<ConnectionState.Connected>().wireless)
        server.soTimeout = 200 // four times as long as the probe waits, and less than a missed heartbeat
        val probed = try { server.accept().also { it.close() } } catch (e: java.net.SocketTimeoutException) { null }
        assertEquals(null, probed)
        wifi.send(JSONObject().put("type", "ping").put("t_us", 7))
        assertEquals("pong", wifi.recvType("pong").getString("type"))
        assertTrue(states.none { it is ConnectionState.Disconnected || it is ConnectionState.AuthFailed })
    }

    @Test
    fun aPcThatRefusesDoesNotKeepOthersFromConnecting() {
        val lan = LanRoute(lanAddress, TestTls.fingerprint("pc"))
        connectTo { listOf(Attempt(UsbRoute(server.localPort), listOf(laptop)), Attempt(lan, listOf(desk))) }
        FakeHostSide(server.accept(), key, acceptProof = false, hostId = laptop.hostId)
        FakeHostSide(lanServer.accept(), key, hostId = desk.hostId)
        assertEquals("pad-desk", awaitState<ConnectionState.Connected>().session.keyId)
    }

    @Test
    fun choosingAnotherPcLeavesTheCurrentOneAtOnceAndDisconnectStaysDisconnected() {
        val usb = Attempt(UsbRoute(server.localPort), listOf(desk))
        val lan = Attempt(LanRoute(lanAddress, TestTls.fingerprint("pc")), listOf(laptop))
        var plan = listOf(usb, lan)
        val conn = connectTo { plan }
        val first = FakeHostSide(server.accept(), key, hostId = desk.hostId)
        awaitState<ConnectionState.Connected>()
        plan = listOf(lan, usb)
        conn.replan()
        assertEquals("user", first.recvType("bye").getString("reason"))
        val second = FakeHostSide(lanServer.accept(), otherKey, hostId = laptop.hostId)
        assertEquals("pad-laptop", awaitState<ConnectionState.Connected>().session.keyId)
        plan = emptyList()
        conn.replan()
        assertEquals("user", second.recvType("bye").getString("reason"))
        awaitState<ConnectionState.Idle>()
    }

    @Test
    fun onlyAUserOnThePcEndsTheConnectionForGood() {
        connect(Credentials("pad-01", key))
        FakeHostSide(server.accept(), key).send(JSONObject().put("type", "bye").put("reason", "restart"))
        val again = FakeHostSide(server.accept(), key)
        assertTrue(hostDisconnects.isEmpty())
        again.send(JSONObject().put("type", "bye").put("reason", "user"))
        assertTrue(hostDisconnects.poll(5, TimeUnit.SECONDS) != null)
    }

    @Test
    fun volumeStateReachesTheListenerAndChangesAreCoalesced() {
        val conn = connect(Credentials("pad-01", key))
        val host = FakeHostSide(server.accept(), key)
        awaitState<ConnectionState.Connected>()
        host.send(JSONObject().put("type", "volume_state").put("level", 0.3).put("muted", false).put("device", "Bar"))
        val deadline = System.nanoTime() + 5_000_000_000L
        var volume: VolumeState? = null
        while (volume == null && System.nanoTime() < deadline) {
            volume = (states.poll(100, TimeUnit.MILLISECONDS) as? ConnectionState.Connected)?.volume
        }
        assertEquals(VolumeState(0.3, false, "Bar"), volume)

        conn.setVolume(level = 0.4)
        conn.setVolume(level = 0.45, muted = true) // usually merged with the first
        var sent = host.recvType("volume")
        while (sent.optDouble("level") != 0.45) sent = host.recvType("volume")
        assertEquals(0.45, sent.getDouble("level"), 1e-9)
        assertTrue(sent.getBoolean("muted"))
        conn.setVolume(level = 2.0)
        assertEquals(1.0, host.recvType("volume").getDouble("level"), 0.0)
    }

    @Test
    fun mirrorGoesOutInOrderAndHostMessagesArrive() {
        val conn = connect(Credentials("pad-01", key))
        val host = FakeHostSide(server.accept(), key)
        awaitState<ConnectionState.Connected>()
        host.send(
            JSONObject().put("type", "displays").put(
                "displays", org.json.JSONArray().put(JSONObject().put("id", "HDMI-1").put("name", "TV").put("width", 1920).put("height", 1080)),
            ),
        )
        host.send(JSONObject().put("type", "mirror_state").put("state", "showing").put("display", "HDMI-1"))
        host.send(JSONObject().put("type", "mirror_keyframe_request").put("stream_epoch", 1))
        val deadline = System.nanoTime() + 5_000_000_000L
        var seen: ConnectionState.Connected? = null
        while (System.nanoTime() < deadline) {
            val s = states.poll(100, TimeUnit.MILLISECONDS) as? ConnectionState.Connected ?: continue
            if (s.mirror != null) { seen = s; break }
        }
        assertEquals(listOf("HDMI-1"), seen!!.displays.map { it.id })
        assertEquals("showing", seen.mirror!!.state)
        assertTrue(mirrorKeyframes.poll(5, TimeUnit.SECONDS) != null)

        conn.mirrorControl(JSONObject().put("type", "mirror_start").put("display", "HDMI-1").put("stream_epoch", 1))
        val data = ByteArray(100_000) { it.toByte() }
        assertTrue(conn.mirrorUnit(AccessUnit(1, 5, data, keyframe = true, configOnly = false)))
        assertEquals("mirror_start", host.recvType("mirror_start").getString("type"))
        val unit = host.recvMirrorUnit()
        assertEquals(1L, unit.streamEpoch)
        assertTrue(unit.keyframe)
        assertTrue(data.contentEquals(unit.data))
    }
}
