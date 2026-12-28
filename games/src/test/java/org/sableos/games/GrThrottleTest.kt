package org.sableos.games

import org.junit.Assert.assertEquals
import org.junit.Test

class GrThrottleTest {
    @Test
    fun touchHoldsDoNotExpireLikeKeyboardRepeats() {
        val throttle = GrThrottle()
        throttle.press(1f, 0L)
        assertEquals(0f, throttle.value(1000L), 0f)
        throttle.touchPress(1f)
        assertEquals(1f, throttle.value(10_000L), 0f)
        throttle.touchRelease(1f)
        assertEquals(0f, throttle.value(10_000L), 0f)
    }

    @Test
    fun overlappingHoldsAndPauseDoNotLeaveThrottleStuck() {
        val throttle = GrThrottle()
        throttle.touchPress(1f)
        throttle.touchPress(-1f)
        assertEquals(-1f, throttle.value(100L), 0f)
        throttle.touchRelease(-1f)
        assertEquals(1f, throttle.value(200L), 0f)
        throttle.clear()
        assertEquals(0f, throttle.value(300L), 0f)
    }
}
