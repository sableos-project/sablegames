package org.sableos.games

/** How the window is shaped: a square keyboard-phone panel or a landscape window, or a tall phone window. */
internal enum class ScreenShape { Square, Tall }

/** The window's width class, in the same steps as the design module (600 and 840 dp). */
internal enum class SizeClass { Compact, Medium, Expanded }

/**
 * What the screen needs from a game's layout, worked out from the window alone, so the 720 x 720 Q25,
 * a 1080 x 2400 phone and a tablet each get sizes that fit them. Pure Kotlin, so it is tested off-device.
 *
 * A keyboard phone keeps its thin bar and small tabs. A touch-only phone ([touchFirst]) gets a taller
 * bar and tabs of at least [MIN_TOUCH_DP], and a wide window gets a content column of at most
 * [contentMaxWidthDp] so boards and buttons don't stretch across a tablet.
 */
internal data class DisplayProfile(
    val widthDp: Float,
    val heightDp: Float,
    val touchFirst: Boolean,
    val fontScale: Float = 1f,
) {
    val shape: ScreenShape
        get() = if (heightDp < widthDp * GameLayout.TALL_RATIO) ScreenShape.Square else ScreenShape.Tall

    val sizeClass: SizeClass
        get() =
            when {
                widthDp < COMPACT_MAX_DP -> SizeClass.Compact
                widthDp < MEDIUM_MAX_DP -> SizeClass.Medium
                else -> SizeClass.Expanded
            }

    /** Hardware controls and the window shape are independent. A touch window always gets controls. */
    val controlsBesideBoard: Boolean
        get() = touchFirst && widthDp >= 600f && widthDp >= heightDp * GameLayout.TALL_RATIO

    /** Leave enough room for the board while fitting a usable control column. */
    val touchControlWidthDp: Float
        get() = minOf(320f, widthDp * 0.42f)

    /** On a short touch window the control panel scrolls independently of the game canvas. */
    val touchControlMaxHeightDp: Float
        get() = heightDp * 0.5f

    /** Fit square boards to the measured play area without stretching or negative sizes. */
    val touchBoardSideDp: Float
        get() = minOf(widthDp, heightDp, TABLET_COLUMN_DP).coerceAtLeast(0f)

    /** The height of the bar over the board. */
    val barDp: Float get() = if (touchFirst) TOUCH_BAR_DP else KEYBOARD_BAR_DP

    /** The height of a tab in the bar; a touch phone's tabs are big enough to hit with a finger. */
    val tabDp: Float get() = if (touchFirst) MIN_TOUCH_DP else KEYBOARD_TAB_DP

    /** The bar's text size, grown a little on a roomy screen. */
    val barTextSp: Float get() = if (touchFirst) 14f else 12f

    /** The widest the content may be: the window on a phone, a column on a tablet. */
    val contentMaxWidthDp: Float
        get() = if (sizeClass == SizeClass.Compact) widthDp else minOf(widthDp, TABLET_COLUMN_DP)

    /** True when the bar and tabs must be enlarged to stay usable by touch. */
    val bigTargets: Boolean get() = touchFirst

    companion object {
        const val COMPACT_MAX_DP = 600f
        const val MEDIUM_MAX_DP = 840f
        const val MIN_TOUCH_DP = 48f
        const val TOUCH_BAR_DP = 56f
        const val KEYBOARD_BAR_DP = 22f
        const val KEYBOARD_TAB_DP = 18f
        const val TABLET_COLUMN_DP = 560f
    }
}
