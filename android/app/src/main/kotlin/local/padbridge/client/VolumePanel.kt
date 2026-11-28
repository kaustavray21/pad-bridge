package local.padbridge.client

import android.content.Context
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.os.Handler
import android.os.Looper
import android.view.Gravity
import android.widget.LinearLayout
import android.widget.SeekBar
import android.widget.TextView
import java.util.Locale
import local.padbridge.client.protocol.VolumeState

/**
 * The PC volume slider (PROTOCOL.md §7.4). It appears on a volume key press, can be dragged
 * or tapped (speaker icon = mute) while shown, and hides itself after a few idle seconds.
 * Touches on it are consumed here, so they never reach the PC.
 */
class VolumePanel(
    context: Context,
    private val onLevel: (Double) -> Unit,
    private val onMuteToggle: () -> Unit,
) : LinearLayout(context) {
    private val handler = Handler(Looper.getMainLooper())
    private val hide = Runnable { if (!dragging) visibility = GONE }
    private var dragging = false
    private val icon: TextView
    private val slider: SeekBar
    private val label: TextView

    init {
        orientation = HORIZONTAL
        gravity = Gravity.CENTER_VERTICAL
        visibility = GONE
        val density = resources.displayMetrics.density
        val pad = (12 * density).toInt()
        setPadding(pad, pad / 2, pad * 2, pad / 2)
        background = GradientDrawable().apply {
            setColor(0xDD202124.toInt())
            cornerRadius = 28 * density
        }
        isClickable = true // swallow touches between the controls
        icon = TextView(context).apply {
            textSize = 24f
            setPadding(pad, pad / 2, pad, pad / 2)
            contentDescription = "Mute or unmute the computer"
            setOnClickListener { onMuteToggle(); poke() }
        }
        slider = SeekBar(context).apply {
            max = 100
            setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
                override fun onProgressChanged(bar: SeekBar, progress: Int, fromUser: Boolean) {
                    if (fromUser) onLevel(progress / 100.0)
                }
                override fun onStartTrackingTouch(bar: SeekBar) { dragging = true; poke() }
                override fun onStopTrackingTouch(bar: SeekBar) { dragging = false; poke() }
            })
        }
        label = TextView(context).apply {
            setTextColor(Color.WHITE)
            textSize = 14f
            maxLines = 1
            minWidth = (48 * density).toInt()
        }
        addView(icon, LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT))
        addView(slider, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f))
        addView(label, LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT))
    }

    /** Shows the panel (or keeps it shown) for another few seconds. */
    fun poke() {
        visibility = VISIBLE
        handler.removeCallbacks(hide)
        handler.postDelayed(hide, HIDE_AFTER_MS)
    }

    fun dismiss() {
        handler.removeCallbacks(hide)
        dragging = false
        visibility = GONE
    }

    fun show(state: VolumeState) {
        icon.text = if (state.muted || state.percent == 0) "🔇" else "🔊"
        if (!dragging) slider.progress = state.percent
        label.text = text(state)
    }

    companion object {
        const val HIDE_AFTER_MS = 2_500L

        fun text(state: VolumeState): String {
            val level = if (state.muted) "muted" else "%d%%".format(Locale.ROOT, state.percent)
            return if (state.device.isEmpty()) "PC $level" else "$level · ${state.device}"
        }
    }

    override fun onDetachedFromWindow() {
        handler.removeCallbacks(hide)
        super.onDetachedFromWindow()
    }
}
