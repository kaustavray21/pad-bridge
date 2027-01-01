package local.padbridge.client

import local.padbridge.client.protocol.HostAddress

/**
 * How to reach the selected PC, best first: a cable, where it announces itself, and where it last
 * was. No other PC is ever tried, not even while the selected one is away (PROTOCOL.md §1.2).
 */
object ConnectPlan {
    /** Try [address], or the cable when null, expecting one of [pcs]. */
    data class Step(val address: HostAddress?, val pcs: List<Pc>)

    /** Nothing to do without a [selected] PC, or when [paused] after "Disconnect". */
    fun steps(pcs: List<Pc>, found: List<FoundPc>, selected: String?, paused: Boolean = false): List<Step> {
        val pc = pcs.firstOrNull { it.keyId == selected }
        if (pc == null || paused) return emptyList()
        val wireless = if (pc.credentials.fingerprint == null) emptyList() else PcFinder.candidates(pc.hostId, found, pc.address)
        return (listOf(null) + wireless).map { Step(it, listOf(pc)) }
    }
}
