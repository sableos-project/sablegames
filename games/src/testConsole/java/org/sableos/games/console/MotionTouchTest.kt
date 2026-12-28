package org.sableos.games.console

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class MotionTouchTest {
    @Test
    fun builtInsHaveOnlyMeaningfulActionsDuringMotionPlay() {
        for (id in listOf("tilt_maze", "motion_2048", "sky_roll", "tilt_circuit")) {
            assertTrue(ConsoleKeys.motionActions(id, "playing").isEmpty())
        }
        assertEquals(listOf("Boost" to "space"), ConsoleKeys.motionActions("tilt_racer", "playing"))
        assertEquals(listOf("Boost" to "space"), ConsoleKeys.motionActions("ramp_rush", "playing"))
        assertEquals(listOf("Undo" to "u"), ConsoleKeys.motionActions("sokoban_tilt", "playing"))
        assertEquals(listOf("New maze" to "n"), ConsoleKeys.motionActions("ball_maze", "playing"))
        assertEquals(listOf("shape", "feel", "level", "space"), ConsoleKeys.motionActions("ball_maze", "Up/Down choose").map { it.second })
        assertEquals(listOf("easy", "twisty", "space"), ConsoleKeys.motionActions("tilt_circuit", "Choose a circuit").map { it.second })
        assertTrue(ConsoleKeys.isDiscrete("motion_2048"))
        assertFalse(ConsoleKeys.isDiscrete("tilt_racer"))
        assertEquals(listOf("Maze options" to "m"), ConsoleKeys.pauseActions("ball_maze"))
        assertEquals(listOf("Car colour" to "c"), ConsoleKeys.pauseActions("tilt_racer"))
        assertEquals(listOf("Restart level" to "r"), ConsoleKeys.pauseActions("sky_roll"))
        assertTrue(ConsoleKeys.pauseActions("motion_2048").isEmpty())
    }

    @Test
    fun displayRotationTransformsBothSensorAxes() {
        assertEquals(1.0 to 2.0, TiltAxes.screen(1.0, 2.0, 0))
        assertEquals(2.0 to -1.0, TiltAxes.screen(1.0, 2.0, 1))
        assertEquals(-1.0 to -2.0, TiltAxes.screen(1.0, 2.0, 2))
        assertEquals(-2.0 to 1.0, TiltAxes.screen(1.0, 2.0, 3))
    }
}
