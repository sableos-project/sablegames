package org.sableos.games

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** Sizes follow the window and whether the phone has a keyboard, not the phone's model. */
class DisplayProfileTest {
    @Test
    fun keyboardPhonesKeepTheThinBar() {
        val q25 = DisplayProfile(411f, 387f, touchFirst = false)
        assertEquals(ScreenShape.Square, q25.shape)
        assertEquals(22f, q25.barDp, 0f)
        assertEquals(18f, q25.tabDp, 0f)
        assertFalse(q25.bigTargets)
    }

    @Test
    fun touchPhonesGetFingerSizedTabs() {
        val phone = DisplayProfile(411f, 890f, touchFirst = true)
        assertEquals(ScreenShape.Tall, phone.shape)
        assertEquals(SizeClass.Compact, phone.sizeClass)
        assertTrue(phone.tabDp >= DisplayProfile.MIN_TOUCH_DP)
        assertEquals(411f, phone.contentMaxWidthDp, 0f)
    }

    @Test
    fun landscapeTouchPhoneDoesNotReserveGenericSideControls() {
        val landscape = DisplayProfile(890f, 411f, touchFirst = true)
        assertEquals(ScreenShape.Square, landscape.shape)
        assertEquals(SizeClass.Expanded, landscape.sizeClass)
        assertFalse(landscape.controlsBesideBoard)
        assertEquals(0f, landscape.touchControlWidthDp, 0f)
    }

    @Test
    fun touchOnlySquareAndSmallWindowsKeepTheControlPanel() {
        val square = DisplayProfile(411f, 411f, touchFirst = true)
        assertEquals(ScreenShape.Square, square.shape)
        assertFalse(square.controlsBesideBoard)
        assertTrue(square.bigTargets)
        assertEquals(205.5f, square.touchControlMaxHeightDp, 0f)
        val narrow = DisplayProfile(320f, 260f, touchFirst = true)
        assertFalse(narrow.controlsBesideBoard)
        assertEquals(130f, narrow.touchControlMaxHeightDp, 0f)
        assertFalse(DisplayProfile(890f, 411f, touchFirst = false).controlsBesideBoard)
    }

    @Test
    fun theTouchBoardFitsTheActualMeasuredPlayArea() {
        assertEquals(320f, DisplayProfile(320f, 580f, true).touchBoardSideDp, 0f)
        assertEquals(230f, DisplayProfile(510f, 230f, true).touchBoardSideDp, 0f)
        assertEquals(560f, DisplayProfile(1000f, 1200f, true).touchBoardSideDp, 0f)
        assertEquals(0f, DisplayProfile(320f, 0f, true).touchBoardSideDp, 0f)
    }

    @Test
    fun aTabletGetsAColumn() {
        val tablet = DisplayProfile(800f, 1280f, touchFirst = true)
        assertEquals(SizeClass.Medium, tablet.sizeClass)
        assertEquals(DisplayProfile.TABLET_COLUMN_DP, tablet.contentMaxWidthDp, 0f)
    }

    @Test
    fun unknownPhonesWithoutAKeyboardAreTouchFirst() {
        assertFalse(DeviceProfile.Other.hasKeyboard)
        assertTrue(DeviceProfile.Q25.hasKeyboard)
        assertTrue(DeviceProfile.KeyboardNoArrows.hasKeyboard)
        assertTrue(DeviceProfile.KeyboardWithArrows.hasKeyboard)
    }

    @Test
    fun touchHintsNeverNameKeys() {
        assertEquals(TOUCH_HINT, touchHint("Arrows move, Enter or Space places a disc."))
        assertEquals("Tap turns, swipes move.", touchHint("Tap turns, swipes move."))
        assertEquals(TOUCH_HINT, touchHint("Swipe or use arrows and Enter."))
    }
}
