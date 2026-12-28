package org.sableos.games

/** Immutable candidate state, independent of the solved-board protocol. */
internal data class SudokuNotes(
    private val masks: List<Int> = List(81) { 0 },
) {
    fun digits(cell: Int): List<Int> = (1..9).filter { masks[cell] and (1 shl it) != 0 }

    fun toggle(
        cell: Int,
        digit: Int,
        board: String,
        puzzle: String,
    ): SudokuNotes {
        if (cell !in masks.indices || digit !in 1..9 || board[cell] != '0' || puzzle[cell] != '0') return this
        return copy(masks = masks.toMutableList().apply { this[cell] = this[cell] xor (1 shl digit) })
    }

    fun clear(cell: Int): SudokuNotes =
        if (masks[cell] == 0) {
            this
        } else {
            copy(masks = masks.toMutableList().apply { this[cell] = 0 })
        }
}

internal data class SudokuSnapshot(val answer: String, val notes: SudokuNotes)
