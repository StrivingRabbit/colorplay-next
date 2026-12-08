package io.github.hypercar.update

import org.junit.Assert.*
import org.junit.Test

class UpdateCheckRequestsTest {
    @Test fun openingAlwaysChecksAgainAfterThePreviousCheckFinishes() {
        val gate = UpdateCheckRequests()
        val first = gate.begin(automatic = true)!!
        assertTrue(gate.finish(first))
        val second = gate.begin(automatic = true)!!
        assertTrue(second > first)
        assertTrue(gate.isCurrent(second))
        assertFalse(gate.isCurrent(first))
    }

    @Test fun concurrentAutomaticRequestsDoNotDuplicateTheActiveCheck() {
        val gate = UpdateCheckRequests()
        val first = gate.begin(automatic = true)!!
        assertNull(gate.begin(automatic = true))
        assertTrue(gate.isCurrent(first))
    }

    @Test fun openingDoesNotSupersedeAnExplicitCheck() {
        val gate = UpdateCheckRequests()
        val manual = gate.begin(automatic = false)!!
        assertNull(gate.begin(automatic = true))
        assertTrue(gate.isCurrent(manual))
    }

    @Test fun explicitCheckSupersedesAnOlderAutomaticResult() {
        val gate = UpdateCheckRequests()
        val auto = gate.begin(automatic = true)!!
        val manual = gate.begin(automatic = false)!!
        assertFalse(gate.isCurrent(auto))
        assertTrue(gate.isCurrent(manual))
        assertFalse(gate.finish(auto))
        assertNull(gate.begin(automatic = true))
        assertTrue(gate.finish(manual))
    }

    @Test fun channelChangeInvalidatesOldCallbacksAndAllowsANewCheck() {
        val gate = UpdateCheckRequests()
        val previous = gate.begin(automatic = true)!!
        gate.invalidate()
        assertFalse(gate.isCurrent(previous))
        assertFalse(gate.finish(previous))
        val next = gate.begin(automatic = false)!!
        assertTrue(gate.isCurrent(next))
    }

    @Test fun cancelledOrFailedCheckCanBeRetriedOnTheNextOpening() {
        val gate = UpdateCheckRequests()
        val first = gate.begin(automatic = true)!!
        assertTrue(gate.finish(first))
        assertFalse(gate.finish(first))
        assertNotNull(gate.begin(automatic = true))
    }
}
