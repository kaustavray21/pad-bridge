package local.padbridge.client.protocol

import java.io.IOException
import java.net.InetSocketAddress
import java.net.Socket
import java.security.MessageDigest
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSocket
import javax.net.ssl.TrustManager
import javax.net.ssl.X509TrustManager

/** One way to reach the PC (PROTOCOL.md §1). */
interface Route {
    /** The PC's address on the local network; null over USB. */
    val address: HostAddress?

    /** Connects within about [timeoutMs]; throws IOException. */
    fun open(timeoutMs: Int): Socket
}

/** Through the USB cable: plain TCP to this device's end of `adb reverse`. */
class UsbRoute(private val port: Int = ProtocolVersion.DEFAULT_PORT, private val host: String = "127.0.0.1") : Route {
    override val address = null

    override fun open(timeoutMs: Int): Socket = Socket().also { socket ->
        try {
            socket.connect(InetSocketAddress(host, port), timeoutMs)
            socket.tcpNoDelay = true
        } catch (e: IOException) {
            socket.closeQuietly()
            throw e
        }
    }
}

/** An address a PC may be reachable at. */
data class HostAddress(val host: String, val port: Int = ProtocolVersion.WIRELESS_PORT) {
    override fun toString() = if (port == ProtocolVersion.WIRELESS_PORT) host else "$host:$port"

    companion object {
        /** "192.168.1.4", "my-pc.local", or either with ":port"; null if it cannot be one. */
        fun parse(text: String): HostAddress? {
            val match = Regex("""([A-Za-z0-9][A-Za-z0-9.-]{0,252})(?::(\d{1,5}))?""").matchEntire(text.trim()) ?: return null
            val port = match.groupValues[2].ifEmpty { null }?.toInt() ?: ProtocolVersion.WIRELESS_PORT
            return if (port in 1..65_535) HostAddress(match.groupValues[1], port) else null
        }
    }
}

/** Over the local network: TLS to the one PC whose certificate has [fingerprint] (§1.1). */
class LanRoute(
    override val address: HostAddress,
    private val fingerprint: ByteArray,
    private val newSocket: () -> Socket = ::Socket,
) : Route {
    override fun open(timeoutMs: Int): Socket = PinnedTls.connect(address, fingerprint, timeoutMs, newSocket).socket
}

/**
 * TLS where the certificate itself is the identity. Names, issuers, and dates are ignored on
 * purpose: only the SHA-256 fingerprint counts, learned while pairing.
 */
object PinnedTls {
    class Connection(val socket: SSLSocket, val fingerprint: ByteArray)

    /** With no [expected] fingerprint any certificate is accepted: only for pairing (§5.5),
     *  where the code compared by the user covers the returned fingerprint. */
    fun connect(address: HostAddress, expected: ByteArray?, timeoutMs: Int, newSocket: () -> Socket = ::Socket): Connection {
        val trust = PinTrustManager(expected)
        val context = SSLContext.getInstance("TLS").apply { init(null, arrayOf<TrustManager>(trust), null) }
        val plain = newSocket()
        try {
            plain.connect(InetSocketAddress(address.host, address.port), timeoutMs)
            plain.tcpNoDelay = true
            plain.soTimeout = timeoutMs
            val socket = context.socketFactory.createSocket(plain, address.host, address.port, true) as SSLSocket
            socket.enabledProtocols = socket.supportedProtocols.filter { it == "TLSv1.2" || it == "TLSv1.3" }.toTypedArray()
            socket.startHandshake()
            val seen = fingerprint(socket.session.peerCertificates.first().encoded)
            // The trust manager already checked this; a resumed session could have skipped it.
            if (expected != null && !MessageDigest.isEqual(seen, expected)) throw CertificateException(WRONG_PC)
            return Connection(socket, seen)
        } catch (e: Exception) {
            plain.closeQuietly()
            if (generateSequence<Throwable>(e) { it.cause }.any { it is CertificateException }) throw WrongHostException()
            throw e as? IOException ?: IOException(e.message ?: "TLS failed", e)
        }
    }

    fun fingerprint(der: ByteArray): ByteArray = MessageDigest.getInstance("SHA-256").digest(der)

    @Suppress("CustomX509TrustManager") // pinning one self-signed certificate needs one
    private class PinTrustManager(private val expected: ByteArray?) : X509TrustManager {
        override fun checkServerTrusted(chain: Array<X509Certificate>, authType: String) {
            val leaf = chain.firstOrNull() ?: throw CertificateException("no certificate")
            if (expected != null && !MessageDigest.isEqual(fingerprint(leaf.encoded), expected)) throw CertificateException(WRONG_PC)
        }

        override fun checkClientTrusted(chain: Array<X509Certificate>, authType: String) = throw CertificateException("not a server")

        override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
    }

    private const val WRONG_PC = "not the paired PC"
}

/** Something answered at the PC's address, but it is not the PC this device was paired with. */
class WrongHostException : IOException("this is not the PC you paired with; pair again if its Konkatter was reinstalled")
