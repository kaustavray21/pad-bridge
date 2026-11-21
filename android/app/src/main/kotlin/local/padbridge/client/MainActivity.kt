package local.padbridge.client

import android.app.Activity
import android.os.Bundle
import android.view.Gravity
import android.widget.TextView
import local.padbridge.client.protocol.ProtocolVersion

/** Scaffold screen: shows the app and protocol version until the display surface lands (P1.8). */
class MainActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(
            TextView(this).apply {
                gravity = Gravity.CENTER
                textSize = 20f
                text = statusText(BuildConfig.VERSION_NAME)
            },
        )
    }

    companion object {
        fun statusText(versionName: String): String =
            "PadBridge $versionName\nprotocol ${ProtocolVersion.STRING}\nwaiting for host"
    }
}
