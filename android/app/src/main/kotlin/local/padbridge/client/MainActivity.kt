package local.padbridge.client

import android.app.Activity
import android.os.Build
import android.os.Bundle
import android.graphics.Typeface
import android.view.Gravity
import android.widget.FrameLayout
import android.widget.TextView
import java.util.Locale
import local.padbridge.client.protocol.ClientHandshake
import local.padbridge.client.protocol.ConnectionState
import local.padbridge.client.protocol.HostConnection
import local.padbridge.client.protocol.HostStatus
import local.padbridge.client.protocol.ProtocolVersion

/** Status screen until the display surface lands (P1.8). Connects while visible. */
class MainActivity : Activity() {
    private lateinit var status: TextView
    private lateinit var connection: HostConnection

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        status = TextView(this).apply {
            typeface = Typeface.MONOSPACE
            textSize = 18f
            setLineSpacing(0f, 1.25f)
            val pad = (32 * resources.displayMetrics.density).toInt()
            setPadding(pad, pad, pad, pad)
        }
        setContentView(
            FrameLayout(this).apply {
                addView(status, FrameLayout.LayoutParams(-2, -2, Gravity.CENTER))
            },
        )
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
            val host = when (state) {
                ConnectionState.NotPaired -> "not paired — run `padbridge pair` on the computer"
                ConnectionState.Connecting -> "connecting…"
                is ConnectionState.Connected -> "connected · session ${state.session.sessionId.take(8)}" +
                    (state.rttMs?.let { " · rtt %.1f ms".format(Locale.ROOT, it) } ?: "")
                is ConnectionState.Disconnected -> "waiting (${state.reason})"
                is ConnectionState.AuthFailed -> "pairing rejected — run `padbridge pair` again"
            }
            val lines = mutableListOf(
                "PadBridge $versionName · protocol ${ProtocolVersion.STRING}",
                "",
                row("host", host),
            )
            if (state is ConnectionState.Connected) {
                lines += row("caps", state.session.capabilities.sorted().joinToString(", "))
                val status = state.hostStatus
                if (status == null) {
                    lines += row("status", "waiting for host status…")
                } else {
                    for (key in HostStatus.COMPONENTS) {
                        val c = status.components.getValue(key)
                        val name = if (c.name.isNotEmpty()) " (${c.name})" else ""
                        lines += row(key, "${c.state}$name")
                        if (c.detail.isNotEmpty()) lines += row("", c.detail)
                    }
                }
            }
            return lines.joinToString("\n")
        }

        private fun row(label: String, value: String) = "%-8s %s".format(Locale.ROOT, label, value).trimEnd()
    }
}
