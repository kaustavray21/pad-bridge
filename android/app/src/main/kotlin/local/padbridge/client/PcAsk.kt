package local.padbridge.client

import local.padbridge.client.protocol.ClientDevice
import local.padbridge.client.protocol.HostAddress

/**
 * A PC asking this device to do something (PROTOCOL.md §1.2). Anyone on the network can fake
 * one: it may only lead to a question, or to a PC that then proves itself.
 */
data class PcAsk(
    val action: String,
    val pcName: String,
    val hostId: String,
    val address: HostAddress,
    /** A new random name each time the PC's user clicks. */
    val announcement: String = "",
) {
    /** What a "no" refuses: pairing with this PC at all, but only this one request to use it. */
    val refusal: String get() = if (action == PAIR) "pair $hostId" else "connect $announcement"

    companion object {
        const val PAIR = "pair"
        const val CONNECT = "connect"

        /** Null unless it is meant for the device [own]. */
        fun from(own: String, address: HostAddress?, announcement: String = "", text: (String) -> String): PcAsk? {
            val action = text("do")
            if (text("for") != own || address == null || action !in setOf(PAIR, CONNECT)) return null
            val name = text("name").filterNot(Char::isISOControl).trim().take(ClientDevice.MAX_NAME).ifEmpty { address.host }
            return PcAsk(action, name, text("id"), address, announcement)
        }

        /** The PC to connect to because of [ask]: only the [selected] one may come without a question. */
        fun pcToConnect(ask: PcAsk, pcs: List<Pc>, selected: String?, connected: Boolean): Pc? =
            if (ask.action != CONNECT || connected) null else pcs.firstOrNull { it.hostId == ask.hostId && it.keyId == selected }

        /** The one to ask the user about: a PC that wants to pair, or a paired one that wants to be selected. */
        fun question(asks: List<PcAsk>, pcs: List<Pc>, selected: String?, refused: Set<String>): PcAsk? =
            asks.filter { it.refusal !in refused }.firstNotNullOfOrNull { ask ->
                if (ask.action == PAIR) return@firstNotNullOfOrNull ask
                val pc = pcs.firstOrNull { it.hostId == ask.hostId && it.keyId != selected }
                pc?.let { ask.copy(pcName = it.name.ifEmpty { ask.pcName }) } // the name known since pairing
            }
    }
}
