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
    fun landscapeTouchPhoneUsesTheSquareLayout() {
        val landscape = DisplayProfile(890f, 411f, touchFirst = true)
        assertEquals(ScreenShape.Square, landscape.shape)
        assertEquals(SizeClass.Expanded, landscape.sizeClass)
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
    }

    @Test
    fun touchHintsNeverNameKeys() {
        assertEquals(TOUCH_HINT, touchHint("Arrows move, Enter or Space places a disc."))
        assertEquals("Tap turns, swipes move.", touchHint("Tap turns, swipes move."))
    }
}
