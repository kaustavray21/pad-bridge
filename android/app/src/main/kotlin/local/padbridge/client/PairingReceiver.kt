package local.padbridge.client

import android.app.Activity
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.util.Log
import java.util.Base64
import local.padbridge.client.protocol.Credentials

/** Accepts a pairing key from `padbridge pair` over ADB. Protected by the DUMP permission. */
class PairingReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val keyId = intent.getStringExtra("key_id")
        val key = intent.getStringExtra("key")?.let {
            try {
                Base64.getDecoder().decode(it)
            } catch (e: IllegalArgumentException) {
                null
            }
        }
        val valid = keyId != null && keyId.length in 1..64 && key != null && key.size == 32
        val fingerprint = intent.getStringExtra("host_fp")?.takeIf { it.matches(Regex("[0-9a-f]{64}")) }
            ?.let { hex -> ByteArray(32) { hex.substring(it * 2, it * 2 + 2).toInt(16).toByte() } }
        val name = intent.getStringExtra("host_name").orEmpty().filterNot(Char::isISOControl).take(64)
        val saved = valid && PcStore(context).add(Pc(Credentials(keyId!!, key!!, fingerprint), name), chosen = false)
        resultCode = if (saved) Activity.RESULT_OK else Activity.RESULT_CANCELED
        Log.i(TAG, if (saved) "paired $keyId" else "rejected pairing intent")
    }

    private companion object {
        const val TAG = "Konkatter"
    }
}
