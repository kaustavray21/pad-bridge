package local.padbridge.client.protocol

import java.io.IOException
import java.net.Socket
import java.security.MessageDigest
import java.util.Base64
import org.json.JSONObject

/** The code both screens show (PROTOCOL.md §5.5). */
object PairingCode {
    private val LABEL_COMMIT = "padbridge/1 pair-commit".toByteArray(Charsets.US_ASCII)
    private val LABEL_CODE = "padbridge/1 pair-code".toByteArray(Charsets.US_ASCII)

    fun commitment(fingerprint: ByteArray, clientNonce: ByteArray): ByteArray = sha256(LABEL_COMMIT, fingerprint, clientNonce)

    fun code(fingerprint: ByteArray, hostNonce: ByteArray, clientNonce: ByteArray): String {
        val digest = sha256(LABEL_CODE, fingerprint, hostNonce, clientNonce)
        // The first 8 bytes as an unsigned number, modulo a million.
        val value = digest.take(8).fold(0L) { rest, byte -> (rest * 256 + (byte.toInt() and 0xFF)) % 1_000_000 }
        return value.toString().padStart(6, '0')
    }

    private fun sha256(vararg parts: ByteArray): ByteArray =
        MessageDigest.getInstance("SHA-256").apply { parts.forEach(::update) }.digest()
}

sealed interface PairingState {
    data object Connecting : PairingState

    /** Ask the user whether the PC shows [code] too. */
    data class Compare(val hostName: String, val code: String) : PairingState

    /** Accepted here; waiting for the user to accept on the PC. */
    data class WaitingForPc(val hostName: String, val code: String) : PairingState
    data class Paired(val hostName: String) : PairingState
    data class Failed(val reason: String) : PairingState
}

/**
 * Pairs with the PC at [address] on a thread of its own. [onState] and [onPaired] are called
 * from that thread; [onPaired] stores the credentials and returns false if it could not.
 */
class Pairing(
    private val address: HostAddress,
    private val device: ClientDevice,
    /** The key this device already has for the PC with that certificate, if any. */
    private val replaces: (fingerprint: ByteArray) -> String?,
    private val newSocket: () -> Socket = ::Socket,
    private val onPaired: (Credentials, hostName: String) -> Boolean,
    private val onState: (PairingState) -> Unit,
) {
    @Volatile private var socket: Socket? = null
    @Volatile private var cancelled = false
    private var io: HostConnection.FrameIo? = null
    private var compare: PairingState.Compare? = null
    private var accepted = false

    fun start() = Thread(::run, "padbridge-pairing").apply { isDaemon = true }.start()

    /** The user's answer to [PairingState.Compare]. Any thread. */
    fun answer(same: Boolean) {
        Thread({
            val shown = synchronized(this) { compare?.takeIf { !accepted }?.also { accepted = same } } ?: return@Thread
            if (same) onState(PairingState.WaitingForPc(shown.hostName, shown.code))
            try {
                io?.send(JSONObject().put("type", "pair_confirm").put("accepted", same))
            } catch (e: IOException) {
                // The reading thread reports it.
            }
        }, "padbridge-pairing-answer").apply { isDaemon = true }.start()
    }

    fun cancel() {
        cancelled = true
        Thread({ socket?.closeQuietly() }, "padbridge-pairing-cancel").apply { isDaemon = true }.start()
    }

    private fun run() {
        val end = try {
            onState(PairingState.Connecting)
            pair()
        } catch (e: ProtocolException) {
            PairingState.Failed(explain(e))
        } catch (e: IOException) {
            PairingState.Failed("Could not reach the PC at $address. Check that Wireless is on there, and its firewall.")
        }
        if (!cancelled) onState(end)
        socket?.closeQuietly() // last: a TLS close may wait for the other side
    }

    private fun pair(): PairingState {
        val tls = PinnedTls.connect(address, expected = null, CONNECT_TIMEOUT_MS, newSocket)
        socket = tls.socket
        val io = HostConnection.FrameIo(tls.socket.getInputStream(), tls.socket.getOutputStream())
        this.io = io
        expect(io.receiveBlocking(), "challenge")
        val nonce = Proofs.newNonce()
        io.send(
            JSONObject().put("type", "pair_request")
                .put("protocol", JSONObject().put("major", ProtocolVersion.MAJOR).put("minor", ProtocolVersion.MINOR))
                .put("device", device.toJson())
                .put("commitment", Base64.getEncoder().encodeToString(PairingCode.commitment(tls.fingerprint, nonce)))
                .apply { replaces(tls.fingerprint)?.let { put("replaces", it) } },
        )
        val reply = expect(io.receiveBlocking(), "pair_nonce")
        val hostNonce = Proofs.decodeNonce(reply.opt("host_nonce"), "host_nonce")
        val shown = PairingState.Compare(reply.optString("host_name").take(64), PairingCode.code(tls.fingerprint, hostNonce, nonce))
        io.send(JSONObject().put("type", "pair_reveal").put("client_nonce", Base64.getEncoder().encodeToString(nonce)))
        tls.socket.soTimeout = ANSWER_TIMEOUT_MS
        synchronized(this) { compare = shown }
        onState(shown)
        val result = expect(io.receiveBlocking(), "pair_result")
        // A key that arrives before this user agreed may come from a device in the middle.
        if (!synchronized(this) { accepted }) throw ProtocolException("pairing_failed", "the PC did not wait for you")
        val key = Proofs.decodeNonce(result.opt("key"), "key")
        val keyId = result.optString("key_id")
        if (keyId.length !in 1..64) throw ProtocolException("invalid_message", "bad key_id")
        if (!onPaired(Credentials(keyId, key, tls.fingerprint), shown.hostName)) return PairingState.Failed("Could not save the pairing.")
        return PairingState.Paired(shown.hostName)
    }

    private fun expect(message: JSONObject, type: String): JSONObject {
        val actual = message.optString("type")
        if (actual == "error") {
            val code = message.optString("code")
            throw ProtocolException(if (code in ProtocolException.FATAL_CODES) code else "internal", message.optString("message"))
        }
        if (actual != type) throw ProtocolException("not_ready", "expected $type, got '$actual'")
        return message
    }

    private fun explain(e: ProtocolException): String = when (e.code) {
        "pairing_closed" -> "On the PC, open PadBridge and click Pair next to \"Pair a device\". Then try again."
        "pairing_failed" -> "Pairing failed: ${e.detail.ifEmpty { "it was refused" }}."
        else -> "Pairing failed (${e.message})."
    }

    private companion object {
        const val CONNECT_TIMEOUT_MS = 5_000
        const val ANSWER_TIMEOUT_MS = 70_000 // a little longer than the PC waits
    }
}
