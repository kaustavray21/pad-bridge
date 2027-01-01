package local.padbridge.client

enum class SearchState { IDLE, SEARCHING, FINISHED }

/**
 * Decides when to search for PCs, so that nothing searches all the time: for [SEARCH_MS] when
 * the user asks, and shortly for the selected PC when it may have got another address.
 * [start] and [stop] switch the real search; [later] runs something once and returns how to
 * cancel it. Main thread only.
 */
class PcSearch(
    private val start: () -> Unit,
    private val stop: () -> Unit,
    private val later: (Long, () -> Unit) -> (() -> Unit),
    private val now: () -> Long,
    private val onChange: () -> Unit,
) {
    var state = SearchState.IDLE
        private set
    /** What the user's search found. It stays listed until the page is left. */
    var results: List<FoundPc> = emptyList()
        private set
    private var cancelSearch: (() -> Unit)? = null
    private var cancelLookup: (() -> Unit)? = null
    private var failures = 0
    private var lastLookup: Long? = null

    /** The user asks for a search. It does not get longer by asking again. */
    fun search() {
        if (state == SearchState.SEARCHING) return
        endLookup()
        state = SearchState.SEARCHING
        results = emptyList()
        cancelSearch = later(SEARCH_MS, ::finish)
        start()
        onChange()
    }

    /** Ends the user's search; its results stay. */
    fun finish() {
        if (state != SearchState.SEARCHING) return
        cancelSearch?.invoke()
        cancelSearch = null
        state = SearchState.FINISHED
        stop()
        onChange()
    }

    /** The page with the results is left. */
    fun leave() {
        finish()
        state = SearchState.IDLE
        results = emptyList()
    }

    /** The app is not on screen any more. */
    fun hide() {
        finish()
        endLookup()
    }

    /** What the running search sees now; [wanted] when the selected PC is part of it. */
    fun found(pcs: List<FoundPc>, wanted: Boolean) {
        if (state == SearchState.SEARCHING) results = pcs
        if (wanted) endLookup()
    }

    /** The selected PC did not answer. [allowed] while the app is on screen and waits for it on a network. */
    fun failed(allowed: Boolean) {
        failures++
        if (allowed) lookUp()
    }

    fun networkChanged(allowed: Boolean) {
        failures = FAILURES
        lastLookup = null
        if (state == SearchState.SEARCHING) {
            stop() // a search does not follow a change of network
            start()
            return
        }
        endLookup()
        if (allowed) lookUp()
    }

    /** The selected PC answered, or another one was selected: start counting again. */
    fun settled() {
        endLookup()
        failures = 0
        lastLookup = null
    }

    private fun lookUp() {
        val last = lastLookup
        if (failures < FAILURES || state == SearchState.SEARCHING || cancelLookup != null) return
        if (last != null && now() - last < LOOKUP_EVERY_MS) return
        lastLookup = now()
        cancelLookup = later(LOOKUP_MS, ::endLookup)
        start()
    }

    private fun endLookup() {
        val cancel = cancelLookup ?: return
        cancelLookup = null
        cancel()
        stop()
    }

    companion object {
        const val SEARCH_MS = 30_000L
        const val LOOKUP_MS = 10_000L
        const val LOOKUP_EVERY_MS = 60_000L
        private const val FAILURES = 2
    }
}
