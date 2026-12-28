package org.sableos.games.console

/** Transform accelerometer readings into the currently displayed screen axes. */
internal object TiltAxes {
    fun screen(x: Double, y: Double, rotation: Int): Pair<Double, Double> =
        when (rotation) {
            1 -> y to -x
            2 -> -x to -y
            3 -> -y to x
            else -> x to y
        }
}
