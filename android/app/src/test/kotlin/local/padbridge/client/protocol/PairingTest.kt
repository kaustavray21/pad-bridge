package local.padbridge.client.protocol

import java.io.File
import java.net.Socket
import java.util.Base64
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class PairingTest {
    private val server = TestTls.server("pc").apply { soTimeout = 10_000 }
    private val states = LinkedBlockingQueue<PairingState>()
    private var saved: Credentials? = null
    private val hostNonce = ByteArray(32) { 5 }
    private val key = ByteArray(32) { it.toByte() }

    @After
    fun tearDown() = server.close()

    private fun b64(bytes: ByteArray) = Base64.getEncoder().encodeToString(bytes)
    private fun next(): PairingState = states.poll(5, TimeUnit.SECONDS)!!
    private fun pairing() = Pairing(
        HostAddress("127.0.0.1", server.localPort), ClientDevice("jvm", 30), { "pad-old".takeIf { _ -> it.contentEquals(TestTls.fingerprint("pc")) } },
        onPaired = { creds, name -> saved = creds; name == "desk" }, onState = { states.put(it) },
    ).also { it.start() }

    /** The PC up to showing its code. */
    private inner class Host(socket: Socket = server.accept()) {
        val io = HostConnection.FrameIo(socket.getInputStream(), socket.getOutputStream())
        val code: String

        init {
            io.send(JSONObject().put("type", "challenge").put("host_nonce", b64(ByteArray(32))))
            val request = io.receiveBlocking()
            assertEquals("pair_request", request.getString("type"))
            assertEquals("pad-old", request.getString("replaces"))
            io.send(JSONObject().put("type", "pair_nonce").put("host_name", "desk").put("host_nonce", b64(hostNonce)))
            val nonce = Base64.getDecoder().decode(io.receiveBlocking().getString("client_nonce"))
            val fingerprint = TestTls.fingerprint("pc")
            assertEquals(b64(PairingCode.commitment(fingerprint, nonce)), request.getString("commitment"))
            code = PairingCode.code(fingerprint, hostNonce, nonce)
        }

        fun sendKey() = io.send(JSONObject().put("type", "pair_result").put("key_id", "pad-new").put("key", b64(key)))
    }

    @Test
    fun codesMatchTheSharedVectors() {
        val cases = JSONObject(File(Vectors.root, "protocol/test-vectors/v1/pairing.json").readText()).getJSONArray("cases")
        for (i in 0 until cases.length()) {
            val case = cases.getJSONObject(i)
            val fingerprint = Vectors.hex(case.getString("fingerprint_hex"))
            val client = Base64.getDecoder().decode(case.getString("client_nonce_b64"))
            assertEquals(case.getString("commitment_b64"), b64(PairingCode.commitment(fingerprint, client)))
            assertEquals(case.getString("code"), PairingCode.code(fingerprint, Base64.getDecoder().decode(case.getString("host_nonce_b64")), client))
        }
    }

    @Test
    fun pairsOnceBothUsersAgree() {
        val pairing = pairing()
        val host = Host()
        assertEquals(PairingState.Connecting, next())
        assertEquals(PairingState.Compare("desk", host.code), next())
        pairing.answer(true)
        assertEquals(PairingState.WaitingForPc("desk", host.code), next())
        assertTrue(host.io.receiveBlocking().getBoolean("accepted"))
        host.sendKey()
        assertEquals(PairingState.Paired("desk"), next())
        assertEquals("pad-new", saved!!.keyId)
        assertArrayEquals(key, saved!!.key)
        assertArrayEquals(TestTls.fingerprint("pc"), saved!!.fingerprint)
    }

    @Test
    fun aKeyBeforeTheUserAgreedIsRefused() {
        pairing()
        Host().sendKey()
        val end = generateSequence { next() }.first { it is PairingState.Failed || it is PairingState.Paired }
        assertTrue(end is PairingState.Failed)
        assertNull(saved)
    }

    @Test
    fun aClosedPcExplainsWhatToDo() {
        pairing()
        val socket = server.accept()
        val io = HostConnection.FrameIo(socket.getInputStream(), socket.getOutputStream())
        io.send(JSONObject().put("type", "challenge").put("host_nonce", b64(ByteArray(32))))
        io.receiveBlocking()
        io.send(ProtocolException("pairing_closed", "closed").toMessage())
        next()
        assertTrue((next() as PairingState.Failed).reason.contains("Pair a device"))
    }
}
