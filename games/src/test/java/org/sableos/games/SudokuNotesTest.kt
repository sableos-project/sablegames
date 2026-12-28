package org.sableos.games

import android.view.KeyEvent
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class SudokuNotesTest {
    private val empty = "0".repeat(81)

    @Test
    fun candidatesToggleIndependentlyAndCannotChangeAnswers() {
        val notes = SudokuNotes()
        val first = notes.toggle(4, 5, empty, empty)
        val two = first.toggle(4, 3, empty, empty)
        assertEquals(listOf(3, 5), two.digits(4))
        assertEquals(emptyList<Int>(), notes.digits(4))
        assertEquals(listOf(5), first.digits(4))
        assertEquals(listOf(3), two.toggle(4, 5, empty, empty).digits(4))
        assertEquals(emptyList<Int>(), two.clear(4).digits(4))
        assertEquals(two, two.toggle(4, 7, empty.replaceRange(4, 5, "9"), empty))
        assertEquals(two, two.toggle(4, 7, empty, empty.replaceRange(4, 5, "9")))
        assertEquals(two, two.toggle(81, 7, empty, empty))
        assertEquals(two, two.toggle(4, 0, empty, empty))
        assertEquals(listOf(3, 5), SudokuSnapshot("board", two).notes.digits(4))
    }

    @Test
    fun rightShiftAndCtrlUsePhysicalDigitsAndMappedKeyboardLetters() {
        fun command(press: GameKeyPress, profile: DeviceProfile = DeviceProfile.Other) =
            GameKeymap.command(GameKind.Sudoku, press, profile)

        val candidate = GameCommand.Digit(5, candidate = true)
        assertEquals(candidate, command(GameKeyPress(KeyEvent.KEYCODE_5, '%', rightShift = true)))
        assertEquals(candidate, command(GameKeyPress(KeyEvent.KEYCODE_NUMPAD_5, ctrl = true)))
        assertEquals(candidate, command(GameKeyPress(KeyEvent.KEYCODE_D, 'D', rightShift = true), DeviceProfile.Titan2))
        assertEquals(GameCommand.Digit(9, candidate = true), command(GameKeyPress(KeyEvent.KEYCODE_C, ctrl = true), DeviceProfile.Q25))
        assertEquals(GameCommand.Digit(5), command(GameKeyPress(KeyEvent.KEYCODE_5, '5')))
        assertNull(command(GameKeyPress(KeyEvent.KEYCODE_5, rightShift = true, repeatCount = 1)))
        assertNull(command(GameKeyPress(KeyEvent.KEYCODE_U, ctrl = true)))
        assertNull(GameKeymap.command(GameKind.Words, GameKeyPress(KeyEvent.KEYCODE_5, ctrl = true)))
    }
}
