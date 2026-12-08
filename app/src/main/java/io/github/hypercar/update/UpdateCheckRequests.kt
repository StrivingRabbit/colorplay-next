package io.github.hypercar.update

/** Fork-owned single-flight admission; a manual/channel request may supersede an automatic request. */
internal class UpdateCheckRequests {
    private var generation = 0L
    private var running: Long? = null

    @Synchronized fun begin(automatic: Boolean): Long? {
        if (automatic && running != null) return null
        return (++generation).also { running = it }
    }

    @Synchronized fun isCurrent(ticket: Long): Boolean = ticket == generation

    @Synchronized fun finish(ticket: Long): Boolean {
        if (running != ticket) return false
        running = null
        return true
    }

    @Synchronized fun invalidate() {
        generation++
        running = null
    }
}
