package local.padbridge.client.protocol

import java.util.Base64
import local.padbridge.client.protocol.Vectors.hex
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Test

class HandshakeTest {
    private val vec = Vectors.framing.getJSONObject("handshake")
    private val key = hex(vec.getString("key_hex"))
    private val hostNonce = ByteArray(32) { 0xA5.toByte() }
    private val clientNonce = ByteArray(32) { (32 + it).toByte() }
    private val b64 = Base64.getEncoder()

    private fun client(k: ByteArray = key) = ClientHandshake(
        keyId = "pad-01", key = k, capabilities = listOf("video.h264", "input.touch"),
        appVersion = "0.1.0-dev", device = ClientDevice("OPD2305", 34, "0b7d52e19c3fa684", "Tablet"), nonce = clientNonce,
    )

    private fun challenge() = JSONObject().put("type", "challenge").put("host_nonce", b64.encodeToString(hostNonce))

    /** Builds the welcome the Python host would send for the shared vector. */
    private fun welcome(proof: String = vec.getString("welcome_proof")) = JSONObject()
        .put("type", "welcome")
        .put("protocol", JSONObject().put("major", 1).put("minor", 0))
        .put("session_id", "sess-0001")
        .put("host_version", "0.1.0")
        .put("capabilities", JSONArray(listOf("input.touch", "video.h264")))
        .put("heartbeat_ms", 1000)
        .put("auth", JSONObject().put("proof", proof))

    private fun wire(m: JSONObject) = Messages.decode(FrameDecoder().feed(Framing.encode(Messages.encode(m))).single())

    @Test
    fun proofsMatchSharedVector() {
        assertEquals(vec.getString("host_nonce_b64"), b64.encodeToString(hostNonce))
        assertEquals(vec.getString("client_nonce_b64"), b64.encodeToString(clientNonce))
        assertEquals(vec.getString("hello_proof"), Proofs.compute(key, Proofs.LABEL_HELLO, hostNonce, clientNonce))
        assertEquals(vec.getString("welcome_proof"), Proofs.compute(key, Proofs.LABEL_WELCOME, hostNonce, clientNonce))
    }

    @Test
    fun helloCarriesVersionDeviceAndVectorProof() {
        val hello = wire(client().receiveChallenge(wire(challenge())))
        assertEquals(1, hello.getJSONObject("protocol").getInt("major"))
        assertEquals(34, hello.getJSONObject("device").getInt("android_sdk"))
        assertEquals("0b7d52e19c3fa684", hello.getJSONObject("device").getString("id"))
        assertEquals("Tablet", hello.getJSONObject("device").getString("name"))
        val auth = hello.getJSONObject("auth")
        assertEquals("pad-01", auth.getString("key_id"))
        assertEquals(vec.getString("client_nonce_b64"), auth.getString("client_nonce"))
        assertEquals(vec.getString("hello_proof"), auth.getString("proof"))
    }

    @Test
    fun validWelcomeEstablishesSession() {
        val c = client()
        c.receiveChallenge(challenge())
        val session = c.receiveWelcome(wire(welcome()))
        assertEquals(Session("sess-0001", 0, setOf("video.h264", "input.touch"), "pad-01"), session)
        assertEquals(session, c.session)
    }

    @Test
    fun theSessionKnowsWhichPcItIsWith() {
        val c = client()
        c.receiveChallenge(wire(challenge().put("host_id", "3f9a0c417be2d85e").put("host_name", " desk\n")))
        val session = c.receiveWelcome(welcome())
        assertEquals("3f9a0c417be2d85e", session.hostId)
        assertEquals("desk", session.hostName)
        assertEquals(null, ClientHandshake.hostId(challenge().put("host_id", "3F9A")))
    }

    @Test
    fun forgedOrReflectedWelcomeIsRejected() {
        val c = client()
        c.receiveChallenge(challenge())
        val e = assertThrows(ProtocolException::class.java) { c.receiveWelcome(welcome(vec.getString("hello_proof"))) }
        assertEquals("auth_failed", e.code)
    }

    @Test
    fun wrongKeyCannotVerifyHost() {
        val c = client(ByteArray(32) { 1 })
        c.receiveChallenge(challenge())
        assertEquals("auth_failed", assertThrows(ProtocolException::class.java) { c.receiveWelcome(welcome()) }.code)
    }

    @Test
    fun hostErrorIsSurfaced() {
        val c = client()
        c.receiveChallenge(challenge())
        val err = JSONObject().put("type", "error").put("code", "busy").put("fatal", true)
        val e = assertThrows(ProtocolException::class.java) { c.receiveWelcome(err) }
        assertEquals("busy", e.code)
        assertEquals(true, e.fatal)
    }

    @Test
    fun outOfOrderAndMalformedMessages() {
        assertEquals("not_ready", assertThrows(ProtocolException::class.java) { client().receiveWelcome(welcome()) }.code)
        val bad = JSONObject().put("type", "challenge").put("host_nonce", "short")
        assertEquals("invalid_message", assertThrows(ProtocolException::class.java) { client().receiveChallenge(bad) }.code)
    }
}
