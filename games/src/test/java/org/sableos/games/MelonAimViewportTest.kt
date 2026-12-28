package org.sableos.games

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class MelonAimViewportTest {
    @Test
    fun wideAndSquareWindowsContainTheEntireAim() {
        val points = listOf(12f to 5f, 40f to 35f, 94f to 1f)
        for ((width, height) in listOf(1080f to 420f, 720f to 720f, 1920f to 420f, 393f to 780f)) {
            val viewport = MelonAimViewport.fit(width, height, points, 65f, 97f)
            assertTrue(viewport.scale > 0f)
            for ((x, y) in points) {
                assertTrue((x - viewport.left) * viewport.scale in 0f..width)
                assertTrue((y + 4f) * viewport.scale in 0f..height)
            }
        }
    }

    @Test
    fun artworkCoversWideCanvasWithoutMovingGround() {
        for ((width, height) in listOf(1920f to 420f, 720f to 720f, 393f to 780f)) {
            val ground = height * 0.82f
            val scale = MelonAimViewport.backgroundScale(width, height, ground, 1000, 620, 0.86f)
            val top = ground - 0.86f * 620 * scale
            assertTrue(1000 * scale >= width - 0.001f)
            assertTrue(top <= 0.001f)
            assertTrue(top + 620 * scale >= height - 0.001f)
        }
    }

    @Test
    fun previewReachesPredictedEndAndRespondsToAim() {
        val state = MelonsWorld(MelonsLevels.all.first())
        state.setAim(32f, 100f)
        val arc = state.aimTrajectory()
        assertTrue(arc.end.time > 1.1f)
        assertEquals(MelonsWorld.SLING_X to MelonsWorld.SLING_Y, arc.points.first())
        assertEquals(arc.end.x to arc.end.y, arc.points.last())
        assertTrue(arc.points.size in 2..81)
        state.setAim(0f, 20f)
        val short = state.aimTrajectory()
        assertTrue(short.end.x < arc.end.x)
        assertEquals(MelonAimEndKind.Impact, short.end.kind)
        assertEquals(requireNotNull(state.loaded).r, short.end.y, 0.001f)
    }

    @Test
    fun fanLevelsReturnFiniteBoundedSamples() {
        val level = MelonsLevels.all.first { it.fans.isNotEmpty() }
        val world = MelonsWorld(level)
        world.setAim(65f, 100f)
        val arc = world.aimTrajectory()
        assertTrue(arc.points.size in 2..81)
        assertTrue(arc.points.all { it.first.isFinite() && it.second.isFinite() })
        assertEquals(arc.end.x to arc.end.y, arc.points.last())
    }
}
