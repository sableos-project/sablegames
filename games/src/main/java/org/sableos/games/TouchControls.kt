package org.sableos.games

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp

/** A real held touch input; cancellation or removal from composition always releases it. */
@Composable
internal fun HoldControl(
    label: String,
    modifier: Modifier = Modifier,
    onPress: () -> Unit,
    onRelease: () -> Unit,
) {
    val press by rememberUpdatedState(onPress)
    val release by rememberUpdatedState(onRelease)
    Surface(
        modifier = modifier.heightIn(min = DisplayProfile.MIN_TOUCH_DP.dp)
            .semantics { role = Role.Button }
            .pointerInput(Unit) {
                detectTapGestures(onPress = {
                    press()
                    try {
                        tryAwaitRelease()
                    } finally {
                        release()
                    }
                })
            },
        shape = MaterialTheme.shapes.medium,
        color = MaterialTheme.colorScheme.surface,
        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outline),
    ) {
        Box(contentAlignment = Alignment.Center) {
            Text(label, color = MaterialTheme.colorScheme.onSurface)
        }
    }
}

/** Discrete direction controls for games whose gesture input can be hard to use at speed. */
@Composable
internal fun TouchDirections(onDirection: (Int, Int) -> Unit) {
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
        listOf(Triple("←", -1, 0), Triple("↑", 0, -1), Triple("↓", 0, 1), Triple("→", 1, 0)).forEach { (label, dx, dy) ->
            Surface(
                onClick = { onDirection(dx, dy) },
                modifier = Modifier.weight(1f).heightIn(min = DisplayProfile.MIN_TOUCH_DP.dp),
                shape = MaterialTheme.shapes.medium,
                border = BorderStroke(1.dp, MaterialTheme.colorScheme.outline),
            ) {
                Box(contentAlignment = Alignment.Center) { Text(label) }
            }
        }
    }
}
