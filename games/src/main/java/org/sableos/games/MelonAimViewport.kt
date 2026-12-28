package org.sableos.games

internal enum class MelonAimEndKind { Impact, StageEdge, Horizon }

internal data class MelonAimEnd(val time: Float, val x: Float, val y: Float, val kind: MelonAimEndKind)

internal data class MelonAimTrajectory(val points: List<Pair<Float, Float>>, val end: MelonAimEnd)

/** Fit the whole predicted shot in the aiming canvas, with a metres-based ground margin. */
internal data class MelonAimViewport(val left: Float, val scale: Float) {
    companion object {
        /** Cover the entire rectangle while keeping the source ground line at groundY. */
        fun backgroundScale(
            width: Float,
            height: Float,
            groundY: Float,
            imageWidth: Int,
            imageHeight: Int,
            path: Float,
        ): Float = maxOf(
            width / imageWidth,
            groundY / (path * imageHeight),
            (height - groundY) / ((1f - path) * imageHeight),
        )

        fun fit(
            width: Float,
            height: Float,
            points: List<Pair<Float, Float>>,
            targetStart: Float,
            targetEnd: Float,
        ): MelonAimViewport {
            require(width > 0f && height > 0f && points.isNotEmpty())
            val left = (minOf(points.minOf { it.first }, targetStart) - 5f).coerceAtLeast(0f)
            val right = maxOf(points.maxOf { it.first }, targetEnd) + 5f
            val high = maxOf(points.maxOf { it.second }, 6f) + 5f
            val scale = minOf(minOf(width, height) / 30f, width / (right - left), height / (high + 4f))
            return MelonAimViewport(left, scale)
        }
    }
}
