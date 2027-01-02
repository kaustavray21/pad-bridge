package local.padbridge.client.protocol

import java.io.File
import java.net.InetAddress
import java.security.KeyStore
import java.util.concurrent.TimeUnit
import javax.net.ssl.KeyManagerFactory
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLServerSocket

/** Self-signed certificates for tests, made with the JDK's keytool. */
object TestTls {
    private val password = "password".toCharArray()
    private val stores = mutableMapOf<String, KeyStore>()

    @Synchronized
    private fun store(name: String): KeyStore = stores.getOrPut(name) {
        val file = File.createTempFile("padbridge-$name", ".p12").apply { delete() }
        try {
            val process = ProcessBuilder(
                File(System.getProperty("java.home"), "bin/keytool").path, "-genkeypair", "-alias", "id",
                "-keyalg", "EC", "-groupname", "secp256r1", "-dname", "CN=Konkatter", "-storetype", "PKCS12",
                "-keystore", file.path, "-storepass", String(password),
            ).redirectErrorStream(true).start()
            check(process.waitFor(30, TimeUnit.SECONDS) && process.exitValue() == 0) { process.inputStream.reader().readText() }
            KeyStore.getInstance("PKCS12").apply { file.inputStream().use { load(it, password) } }
        } finally {
            file.delete()
        }
    }

    fun fingerprint(name: String): ByteArray = PinnedTls.fingerprint(store(name).getCertificate("id").encoded)

    fun server(name: String): SSLServerSocket {
        val keys = KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm()).apply { init(store(name), password) }
        val context = SSLContext.getInstance("TLS").apply { init(keys.keyManagers, null, null) }
        return context.serverSocketFactory.createServerSocket(0, 5, InetAddress.getLoopbackAddress()) as SSLServerSocket
    }
}
