package local.padbridge.client.protocol

import java.io.File
import org.json.JSONObject

/** Shared protocol vectors from protocol/test-vectors/v1, also used by the Python host tests. */
object Vectors {
    val root: File by lazy {
        File(System.getProperty("padbridge.repoRoot") ?: error("padbridge.repoRoot not set"))
    }
    val framing: JSONObject by lazy {
        JSONObject(File(root, "protocol/test-vectors/v1/framing-handshake.json").readText())
    }

    fun hex(s: String): ByteArray = ByteArray(s.length / 2) { s.substring(it * 2, it * 2 + 2).toInt(16).toByte() }

    fun ByteArray.toHex(): String = joinToString("") { "%02x".format(it) }
}
