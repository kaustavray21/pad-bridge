package local.padbridge.client

import local.padbridge.client.protocol.ClientDevice
import local.padbridge.client.protocol.HostAddress

/**
 * A PC asking this device to do something (PROTOCOL.md §1.2). Anyone on the network can fake
 * one: it may only lead to a question, or to a PC that then proves itself.
 */
data class PcAsk(val action: String, val pcName: String, val hostId: String, val address: HostAddress) {
    companion object {
        const val PAIR = "pair"
        const val CONNECT = "connect"

        /** Null unless it is meant for the device [own]. */
        fun from(own: String, address: HostAddress?, text: (String) -> String): PcAsk? {
            val action = text("do")
            if (text("for") != own || address == null || action !in setOf(PAIR, CONNECT)) return null
            val name = text("name").filterNot(Char::isISOControl).trim().take(ClientDevice.MAX_NAME).ifEmpty { address.host }
            return PcAsk(action, name, text("id"), address)
        }

        /** The PC to connect to because of [ask]: only the [selected] one may come without a question. */
        fun pcToConnect(ask: PcAsk, pcs: List<Pc>, selected: String?, connected: Boolean): Pc? =
            if (ask.action != CONNECT || connected) null else pcs.firstOrNull { it.hostId == ask.hostId && it.keyId == selected }
    }
}
