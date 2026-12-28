package org.sableos.games

import org.junit.Assert.assertEquals
import org.junit.Test

class TouchGamesTest {
    @Test
    fun orientationPolicyKeepsExpandedAndKeyboardWindowsFlexible() {
        for (id in listOf("melons", "tartarus", "tilt_circuit", "ramp_rush", "rummy", "filmi", "mendicot", "callbreak", "judgement", "235")) {
            assertEquals(TouchOrientation.Landscape, TouchGames.orientation(id, false, 393))
            assertEquals(TouchOrientation.System, TouchGames.orientation(id, true, 393))
            assertEquals(TouchOrientation.System, TouchGames.orientation(id, false, 700))
        }
        for (id in listOf("sudoku", "ball_maze", "gridrunner", "snake", "teenpatti", "console", "installer")) {
            assertEquals(TouchOrientation.Portrait, TouchGames.orientation(id, false, 393))
        }
    }

    @Test
    fun statusKeepsStatsAndDropsHotkeys() {
        assertEquals("0.29 km · 87 km/h", touchStatus("0.29 km · 87 km/h · Space boosts"))
        assertEquals("0 of 2 home · 71.3 s", touchStatus("0 of 2 home · 71.3 s · N new maze · M menu"))
        assertEquals("Level 1 of 6 · 0 moves", touchStatus("Level 1 of 6 · 0 moves"))
    }
}
