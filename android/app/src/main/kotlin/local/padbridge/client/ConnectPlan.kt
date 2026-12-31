package local.padbridge.client

import local.padbridge.client.protocol.HostAddress

/**
 * Which PC to connect to, and how, best first: the one the user just chose; then, for PCs
 * that connect automatically, a cable, the one used last, and any other seen on this network.
 * It is asked only while there is no connection, so a working one is never left for another.
 */
object ConnectPlan {
    /** Try [address], or the cable when null, expecting one of [pcs]. */
    data class Step(val address: HostAddress?, val pcs: List<Pc>)

    /** [paused] after "Disconnect": only a PC the user [chosen] may connect. */
    fun steps(pcs: List<Pc>, found: List<FoundPc>, chosen: String? = null, paused: Boolean = false): List<Step> {
        val first = pcs.firstOrNull { it.keyId == chosen }
        val automatic = if (paused) emptyList() else pcs.filter { it.auto && it !== first }.sortedByDescending { it.lastUsed }
        return buildList {
            first?.let {
                add(Step(null, listOf(it)))
                addAll(wireless(it, found, it.address))
            }
            if (automatic.isNotEmpty()) add(Step(null, automatic))
            automatic.forEachIndexed { i, pc ->
                // Only the latest is worth a blind try at its old address: each costs seconds.
                addAll(wireless(pc, found, pc.address.takeIf { i == 0 }))
            }
        }
    }

    private fun wireless(pc: Pc, found: List<FoundPc>, last: HostAddress?): List<Step> =
        if (pc.credentials.fingerprint == null) emptyList() else PcFinder.candidates(pc.hostId, found, last).map { Step(it, listOf(pc)) }
}
