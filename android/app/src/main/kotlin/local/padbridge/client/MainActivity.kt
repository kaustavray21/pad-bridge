package local.padbridge.client

import android.app.Activity
import android.os.Build
import android.os.Bundle
import android.view.Gravity
import android.widget.TextView
import local.padbridge.client.protocol.ClientHandshake
import local.padbridge.client.protocol.ConnectionState
import local.padbridge.client.protocol.HostConnection
import local.padbridge.client.protocol.ProtocolVersion

/** Status screen until the display surface lands (P1.8). Connects while visible. */
class MainActivity : Activity() {
    private lateinit var status: TextView
    private lateinit var connection: HostConnection

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        status = TextView(this).apply {
            gravity = Gravity.CENTER
            textSize = 20f
        }
        setContentView(status)
        val store = PairingStore(this)
        connection = HostConnection(
            credentials = store::load,
            handshake = { creds ->
                ClientHandshake(
                    keyId = creds.keyId,
                    key = creds.key,
                    capabilities = CAPABILITIES,
                    appVersion = BuildConfig.VERSION_NAME,
                    model = Build.MODEL,
                    androidSdk = Build.VERSION.SDK_INT,
                )
            },
            listener = { state -> runOnUiThread { status.text = statusText(BuildConfig.VERSION_NAME, state) } },
        )
        status.text = statusText(BuildConfig.VERSION_NAME, ConnectionState.Connecting)
    }

    override fun onStart() {
        super.onStart()
        connection.start()
    }

    override fun onStop() {
        connection.stop()
        super.onStop()
    }

    companion object {
        val CAPABILITIES = listOf("video.h264", "input.touch", "input.pointer", "input.keyboard", "input.text")

        fun statusText(versionName: String, state: ConnectionState): String {
            val line = when (state) {
                ConnectionState.NotPaired -> "not paired — run `padbridge pair` on the computer"
                ConnectionState.Connecting -> "connecting to host…"
                is ConnectionState.Connected -> "connected · session ${state.session.sessionId}"
                is ConnectionState.Disconnected -> "waiting for host (${state.reason})"
                is ConnectionState.AuthFailed -> "pairing rejected — run `padbridge pair` again"
            }
            return "PadBridge $versionName\nprotocol ${ProtocolVersion.STRING}\n$line"
        }
    }
}
