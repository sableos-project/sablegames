package org.sableos.games

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.width
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import kotlinx.coroutines.delay
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.min
import androidx.compose.ui.unit.sp
import org.sableos.design.SableActionButton
import org.sableos.design.SableSpacing

/**
 * A game control: the on-screen button and the key that does the same. [tab] marks a Pause or New
 * action that the shell's own top-bar tabs replace; the rest go in the pause menu under a shell.
 */
internal data class GameAction(
    val label: String,
    val key: String,
    val active: Boolean = false,
    val tab: Boolean = false,
    val menuOnly: Boolean = false,
    val onClick: () -> Unit,
)

/**
 * Where the board and controls go. A window less than [TALL_RATIO] times as tall as it is wide (the
 * Q25's 720 x 720 square, the Titan 2's and P26's 1440 x 1440) gets a thin [Bar] across the top, with
 * the name, the status and small tabs, and the board fills the square under it. A tall phone keeps
 * the bar, the board as wide as the screen and the buttons under it in one column.
 */
internal object GameLayout {
    const val TALL_RATIO = 1.3f
    val Bar = 22.dp
    val Edge = 4.dp

    fun isSquare(
        widthDp: Float,
        heightDp: Float,
    ): Boolean = heightDp < widthDp * TALL_RATIO

    /** The board's side in a square window: everything under the bar. */
    fun squareBoardSide(
        width: Dp,
        height: Dp,
        bar: Dp = Bar,
    ): Dp = min(height - bar - Edge * 2, width - Edge * 2).coerceAtLeast(0.dp)

    /** The board's side in a tall window: the width, at most 72 % of the height. */
    fun tallBoardSide(
        width: Dp,
        height: Dp,
    ): Dp = min(width - SableSpacing.ScreenHorizontal * 2, height * 0.72f).coerceAtLeast(0.dp)
}

/** The width a board may fill in a square window, for boards that draw wider than they are tall. Null where the board is a square. */
internal val LocalBoardWidth = compositionLocalOf<Dp?> { null }

/** The bar and tab colours: the shell's game palette, or the theme's where there is no shell. */
private data class FrameColors(
    val field: Color,
    val bar: Color,
    val accent: Color,
    val ink: Color,
    val muted: Color,
)

@Composable
private fun frameColors(shell: ShellPlay?): FrameColors {
    val p = shell?.spec?.palette
    val c = MaterialTheme.colorScheme
    return if (p != null) {
        FrameColors(p.field, p.bar, p.accent, p.ink, p.muted)
    } else {
        FrameColors(c.background, c.surface, c.primary, c.onBackground, c.onSurfaceVariant)
    }
}

/** Only aspect-aware cameras and tables may use all of a non-square viewport. */
internal enum class TouchCanvas { Square, Flexible, Table }

/** One game's screen, laid out for the window ([GameLayout]). */
@Composable
internal fun GameFrame(
    title: String,
    subtitle: String,
    statusLabel: String,
    status: String,
    hint: String,
    actions: List<GameAction>,
    touchOnlyHint: String? = null,
    touchCanvas: TouchCanvas = TouchCanvas.Square,
    fixedTouchControls: Boolean = false,
    tallExtras: @Composable ColumnScope.() -> Unit = {},
    board: @Composable (side: Dp) -> Unit,
) {
    val shell = LocalGameShell.current
    val profile = LocalDeviceProfile.current
    val colors = frameColors(shell)
    val tabs =
        if (shell == null) {
            actions
        } else {
            val menuActions = actions.filterNot { it.tab }
            SideEffect { shell.setActions(menuActions) }
            listOfNotNull(
                GameAction("Pause", shell.pauseKey.orEmpty(), onClick = shell.onPause),
                GameAction("New", shell.newKey.orEmpty(), onClick = shell.onNew),
                GameAction("Menu", "", onClick = shell.onMenu),
            )
        }
    Surface(modifier = Modifier.fillMaxSize(), color = colors.field) {
        BoxWithConstraints(Modifier.fillMaxSize().safeDrawingPadding()) {
            val width = maxWidth
            val height = maxHeight
            val display = DisplayProfile(width.value, height.value, touchFirst = !profile.hasKeyboard)
            if (display.touchFirst) {
                val barTabs = if (shell == null) actions.filter { it.tab || it.key == "P" } else listOf(tabs.first())
                val buttons = actions.filterNot { it.tab || it.menuOnly || it in barTabs }
                var showHint by remember(title) { mutableStateOf(true) }
                LaunchedEffect(title) {
                    delay(4200)
                    showHint = false
                }
                Column(Modifier.fillMaxSize()) {
                    TopBar(title, touchStatus(statusLabel), touchStatus(status), barTabs, colors, display)
                    Box(Modifier.weight(1f).fillMaxWidth()) {
                        TouchPlayLayout(
                            actions = buttons,
                            canvas = touchCanvas,
                            fixedControls = fixedTouchControls,
                            extras = tallExtras,
                            board = board,
                        )
                        if (showHint && shell?.suspended != true) {
                            Text(
                                touchOnlyHint ?: touchHint(hint),
                                modifier = Modifier.align(Alignment.TopCenter)
                                    .background(colors.bar.copy(alpha = 0.90f), RoundedCornerShape(6.dp))
                                    .padding(8.dp),
                                color = colors.ink,
                                style = MaterialTheme.typography.bodySmall,
                            )
                        }
                    }
                }
            } else if (display.shape == ScreenShape.Square) {
                Column(Modifier.fillMaxSize()) {
                    TopBar(title, statusLabel, status, tabs, colors, display)
                    Box(Modifier.fillMaxSize().padding(GameLayout.Edge), contentAlignment = Alignment.Center) {
                        CompositionLocalProvider(LocalBoardWidth provides (width - GameLayout.Edge * 2)) {
                            board(GameLayout.squareBoardSide(width, height, display.barDp.dp))
                        }
                    }
                }
            } else {
                val column = display.contentMaxWidthDp.dp
                Column(Modifier.fillMaxSize(), horizontalAlignment = Alignment.CenterHorizontally) {
                    val barTabs = if (shell == null) emptyList() else tabs.takeLast(1)
                    TopBar(title, statusLabel, status, barTabs, colors, display)
                    Column(
                        modifier =
                            Modifier
                                .widthIn(max = column)
                                .fillMaxSize()
                                .verticalScroll(rememberScrollState())
                                .padding(horizontal = SableSpacing.ScreenHorizontal, vertical = SableSpacing.Md),
                        verticalArrangement = Arrangement.spacedBy(SableSpacing.Md),
                    ) {
                        Text(subtitle, color = colors.muted, style = MaterialTheme.typography.bodyMedium)
                        Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
                            board(GameLayout.tallBoardSide(min(width, column), height))
                        }
                        tallExtras()
                        val buttons = (if (shell == null) actions else tabs.dropLast(1) + actions.filterNot { it.tab })
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.spacedBy(SableSpacing.Sm),
                        ) {
                            buttons.forEach { action ->
                                SableActionButton(
                                    text = action.label,
                                    modifier = Modifier.weight(1f),
                                    primary = action.active,
                                    onClick = action.onClick,
                                )
                            }
                        }
                        Text(
                            hint,
                            color = colors.muted,
                            style = MaterialTheme.typography.bodySmall,
                        )
                    }
                }
            }
        }
    }
}

/** Controls use only their measured space; a wide camera is never constrained to a square column. */
@Composable
private fun TouchPlayLayout(
    actions: List<GameAction>,
    canvas: TouchCanvas,
    fixedControls: Boolean,
    extras: @Composable ColumnScope.() -> Unit,
    board: @Composable (Dp) -> Unit,
) {
    BoxWithConstraints(Modifier.fillMaxSize()) {
        val display = DisplayProfile(maxWidth.value, maxHeight.value, touchFirst = true)
        val wide = maxWidth > maxHeight * 1.3f
        val panelWidth = if (wide) maxWidth else display.contentMaxWidthDp.dp
        val columns = if (wide) 5 else 3
        Column(Modifier.fillMaxSize(), horizontalAlignment = Alignment.CenterHorizontally) {
            TouchBoard(Modifier.weight(1f).fillMaxWidth(), canvas, board)
            TouchPanel(
                modifier = Modifier.widthIn(max = panelWidth).fillMaxWidth()
                    .then(if (fixedControls) Modifier else Modifier.heightIn(max = display.touchControlMaxHeightDp.dp)),
                actions = actions,
                columns = columns,
                scroll = !fixedControls,
                extras = extras,
            )
        }
    }
}

@Composable
private fun TouchBoard(modifier: Modifier, canvas: TouchCanvas, board: @Composable (Dp) -> Unit) {
    BoxWithConstraints(modifier.padding(GameLayout.Edge).clipToBounds(), contentAlignment = Alignment.Center) {
        val width = if (canvas == TouchCanvas.Square) minOf(maxWidth, DisplayProfile.TABLET_COLUMN_DP.dp) else maxWidth
        val side = minOf(width, maxHeight)
        if (side > 0.dp) {
            Box(Modifier.width(width).height(maxHeight).clipToBounds().semantics { contentDescription = "Game board" }, contentAlignment = Alignment.Center) {
                CompositionLocalProvider(LocalBoardWidth provides width) {
                    board(side)
                }
            }
        }
    }
}

@Composable
private fun TouchPanel(
    modifier: Modifier,
    actions: List<GameAction>,
    columns: Int,
    scroll: Boolean,
    extras: @Composable ColumnScope.() -> Unit,
) {
    Column(
        modifier.then(if (scroll) Modifier.verticalScroll(rememberScrollState()) else Modifier).padding(horizontal = 8.dp),
        verticalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        extras()
        actions.chunked(columns).forEach { row ->
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                row.forEach { action ->
                    SableActionButton(
                        text = action.label,
                        modifier = Modifier.weight(1f).heightIn(min = DisplayProfile.MIN_TOUCH_DP.dp),
                        primary = action.active,
                        onClick = action.onClick,
                    )
                }
            }
        }
    }
}

/** The thin bar over the board: the game's name in its colour, the status, and the tabs on the right. */
@Composable
private fun TopBar(
    title: String,
    statusLabel: String,
    status: String,
    tabs: List<GameAction>,
    colors: FrameColors,
    display: DisplayProfile,
) {
    Row(
        modifier =
            Modifier
                .fillMaxWidth()
                .height(display.barDp.dp)
                .background(colors.bar)
                .padding(horizontal = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        if (display.touchFirst) {
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.Center) {
                Text(
                    title.uppercase(),
                    color = colors.accent,
                    fontWeight = FontWeight.Bold,
                    fontSize = display.barTextSp.sp,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                Text(
                    listOf(status, statusLabel).filter { it.isNotBlank() }.joinToString(" · "),
                    color = colors.ink,
                    fontSize = 12.sp,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
        } else {
            Text(
                title.uppercase(),
                color = colors.accent,
                fontWeight = FontWeight.Bold,
                fontSize = display.barTextSp.sp,
                letterSpacing = 1.sp,
                maxLines = 1,
            )
            Text(status, color = colors.ink, fontWeight = FontWeight.Bold, fontSize = display.barTextSp.sp, maxLines = 1)
            Text(
                statusLabel,
                color = colors.muted,
                fontSize = 11.sp,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.weight(1f),
            )
        }
        tabs.forEach { Tab(it, colors, display) }
    }
}

/** A small tab in the bar: the label and its key, outlined, filled while [GameAction.active]. */
@Composable
private fun Tab(
    action: GameAction,
    colors: FrameColors,
    display: DisplayProfile,
) {
    Surface(
        onClick = action.onClick,
        modifier = Modifier.height(display.tabDp.dp),
        shape = RoundedCornerShape(5.dp),
        color = if (action.active) colors.accent else Color.Transparent,
        contentColor = if (action.active) colors.bar else colors.ink,
        border = BorderStroke(1.dp, colors.accent.copy(alpha = 0.6f)),
    ) {
        val pad = if (display.bigTargets) 10.dp else 5.dp
        Box(Modifier.padding(horizontal = pad), contentAlignment = Alignment.Center) {
            Text(
                if (action.key.isEmpty() || display.bigTargets) action.label else "${action.label} ${action.key}",
                fontSize = if (display.bigTargets) 13.sp else 10.sp,
                lineHeight = if (display.bigTargets) 16.sp else 12.sp,
                maxLines = 1,
            )
        }
    }
}

/**
 * The hint for a phone with no keyboard: a game's key hints name keys it hasn't got, so a hint is kept only
 * when it already speaks of touch (tap, swipe, drag); otherwise a generic touch line stands in.
 */
internal fun touchHint(hint: String): String {
    val touch = Regex("(?i)\\b(tap|swipe|drag|touch)").containsMatchIn(hint)
    val keyboard = Regex("(?i)\\b(arrows?|trackpad|keyboard|keys?|enter|space|shift|esc|alt|ctrl)\\b").containsMatchIn(hint)
    return if (touch && !keyboard) hint else TOUCH_HINT
}

internal const val TOUCH_HINT = "Use the board and on-screen buttons to play."

/** Remove legacy key-hint clauses without losing live game statistics. */
internal fun touchStatus(status: String): String =
    status.split(" · ").filterNot {
        Regex("(?i)\\b(?:space|enter|arrows?|trackpad|keyboard|up/down|left/right)\\b|^[A-Z] (?:plays|starts|changes|resumes|undos|undoes|new|menu|retries)").containsMatchIn(it)
    }.joinToString(" · ")
