package org.sableos.games

import android.annotation.SuppressLint
import android.app.Activity
import android.content.Context
import android.content.ContextWrapper
import android.content.pm.ActivityInfo
import android.view.WindowManager
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.LifecycleOwner
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat

internal enum class TouchOrientation { Portrait, Landscape, System }

internal object TouchGames {
    private val landscape = setOf(
        "melons", "tartarus", "tilt_circuit", "ramp_rush",
        "rummy", "filmi", "mendicot", "callbreak", "judgement", "235",
    )

    fun orientation(
        id: String,
        keyboard: Boolean,
        smallestWidth: Int,
    ): TouchOrientation =
        when {
            keyboard || smallestWidth >= 600 -> TouchOrientation.System
            id in landscape -> TouchOrientation.Landscape
            else -> TouchOrientation.Portrait
        }
}

private tailrec fun Context.activity(): Activity? =
    when (this) {
        is Activity -> this
        is ContextWrapper -> baseContext.activity()
        else -> null
    }

/** A request, not an assumption: resizable windows may ignore it. Layout still follows real constraints. */
@SuppressLint("SourceLockedOrientationActivity")
@Composable
internal fun TouchGameOrientation(id: String) {
    val activity = LocalContext.current.activity() ?: return
    val profile = LocalDeviceProfile.current
    val config = LocalConfiguration.current
    val orientation = TouchGames.orientation(id, profile.hasKeyboard, config.smallestScreenWidthDp)
    DisposableEffect(activity, orientation) {
        val previous = activity.requestedOrientation
        if (!profile.hasKeyboard) {
            activity.requestedOrientation =
                when (orientation) {
                    TouchOrientation.Portrait -> ActivityInfo.SCREEN_ORIENTATION_SENSOR_PORTRAIT
                    TouchOrientation.Landscape -> ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
                    TouchOrientation.System -> ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED
                }
        }
        onDispose {
            if (!profile.hasKeyboard) activity.requestedOrientation = previous
        }
    }
}

@Composable
internal fun TouchImmersive(playing: Boolean) {
    val activity = LocalContext.current.activity() ?: return
    val lifecycle = (activity as? LifecycleOwner)?.lifecycle
    // Keep-awake follows active play, not touch/keyboard mode or system-bar visibility.
    DisposableEffect(activity, lifecycle, playing) {
        val flag = WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON
        fun update() {
            if (playing && lifecycle?.currentState?.isAtLeast(Lifecycle.State.RESUMED) == true) {
                activity.window.addFlags(flag)
            } else {
                activity.window.clearFlags(flag)
            }
        }
        val observer = LifecycleEventObserver { _, _ -> update() }
        lifecycle?.addObserver(observer)
        update()
        onDispose {
            lifecycle?.removeObserver(observer)
            activity.window.clearFlags(flag)
        }
    }
    val enabled = playing && !LocalDeviceProfile.current.hasKeyboard
    DisposableEffect(activity, enabled) {
        val controller = WindowCompat.getInsetsController(activity.window, activity.window.decorView)
        if (enabled) {
            controller.systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
            controller.hide(WindowInsetsCompat.Type.systemBars())
        }
        onDispose {
            if (enabled) controller.show(WindowInsetsCompat.Type.systemBars())
        }
    }
}
