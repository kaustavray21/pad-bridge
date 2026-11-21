package local.padbridge.client.protocol

import java.security.MessageDigest
import java.security.SecureRandom
import java.util.Base64
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec
import org.json.JSONArray
import org.json.JSONObject

/** Client side of challenge -> hello -> welcome (PROTOCOL.md §5.1). */
data class Session(
    val sessionId: String,
    val minor: Int,
    val capabilities: Set<String>,
    val keyId: String,
    val heartbeatMs: Int = 1000,
)

object Proofs {
    const val NONCE_SIZE = 32
    val LABEL_HELLO = "padbridge/1 hello".toByteArray(Charsets.US_ASCII)
    val LABEL_WELCOME = "padbridge/1 welcome".toByteArray(Charsets.US_ASCII)

    fun compute(key: ByteArray, label: ByteArray, hostNonce: ByteArray, clientNonce: ByteArray): String {
        val mac = Mac.getInstance("HmacSHA256").apply { init(SecretKeySpec(key, "HmacSHA256")) }
        mac.update(label)
        mac.update(hostNonce)
        mac.update(clientNonce)
        return Base64.getEncoder().encodeToString(mac.doFinal())
    }

    fun verify(expected: String, given: String?): Boolean =
        given != null && MessageDigest.isEqual(expected.toByteArray(), given.toByteArray())

    fun decodeNonce(value: Any?, field: String): ByteArray {
        val raw = (value as? String)?.let {
            try {
                Base64.getDecoder().decode(it)
            } catch (e: IllegalArgumentException) {
                null
            }
        }
        if (raw == null || raw.size != NONCE_SIZE) {
            throw ProtocolException("invalid_message", "$field must be base64 of $NONCE_SIZE bytes")
        }
        return raw
    }

    fun newNonce(): ByteArray = ByteArray(NONCE_SIZE).also { SecureRandom().nextBytes(it) }
}

class ClientHandshake(
    private val keyId: String,
    private val key: ByteArray,
    private val capabilities: List<String>,
    private val appVersion: String,
    private val model: String,
    private val androidSdk: Int,
    private val nonce: ByteArray = Proofs.newNonce(),
) {
    private var hostNonce: ByteArray? = null
    var session: Session? = null
        private set

    fun receiveChallenge(challenge: JSONObject): JSONObject {
        require(challenge, "challenge")
        val hn = Proofs.decodeNonce(challenge.opt("host_nonce"), "host_nonce")
        hostNonce = hn
        return JSONObject()
            .put("type", "hello")
            .put("protocol", JSONObject().put("major", ProtocolVersion.MAJOR).put("minor", ProtocolVersion.MINOR))
            .put("app_version", appVersion)
            .put("device", JSONObject().put("model", model).put("android_sdk", androidSdk))
            .put("capabilities", JSONArray(capabilities))
            .put(
                "auth",
                JSONObject()
                    .put("key_id", keyId)
                    .put("client_nonce", Base64.getEncoder().encodeToString(nonce))
                    .put("proof", Proofs.compute(key, Proofs.LABEL_HELLO, hn, nonce)),
            )
    }

    fun receiveWelcome(welcome: JSONObject): Session {
        val hn = hostNonce ?: throw ProtocolException("not_ready", "welcome before challenge")
        require(welcome, "welcome")
        val expected = Proofs.compute(key, Proofs.LABEL_WELCOME, hn, nonce)
        if (!Proofs.verify(expected, welcome.optJSONObject("auth")?.opt("proof") as? String)) {
            throw ProtocolException("auth_failed", "host proof rejected")
        }
        val protocol = welcome.optJSONObject("protocol")
        if (protocol?.optInt("major", -1) != ProtocolVersion.MAJOR) {
            throw ProtocolException("version_unsupported", "host major mismatch")
        }
        val caps = welcome.optJSONArray("capabilities")
            ?.let { arr -> (0 until arr.length()).map { arr.getString(it) }.toSet() }
            .orEmpty()
        val heartbeatMs = welcome.optInt("heartbeat_ms", 1000).coerceIn(100, 10_000)
        return Session(welcome.optString("session_id"), protocol.optInt("minor", 0), caps, keyId, heartbeatMs)
            .also { session = it }
    }

    private fun require(message: JSONObject, type: String) {
        val actual = message.optString("type")
        if (actual == "error") {
            val code = message.optString("code")
            val known = code in ProtocolException.FATAL_CODES || code in ProtocolException.NON_FATAL_CODES
            throw ProtocolException(if (known) code else "internal", message.optString("message"))
        }
        if (actual != type) throw ProtocolException("not_ready", "expected $type, got '$actual'")
    }
}
