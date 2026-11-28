package local.padbridge.client

import android.content.Context
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.view.Gravity
import android.view.View
import android.widget.Button
import android.widget.LinearLayout
import android.widget.RadioButton
import android.widget.RadioGroup
import android.widget.ScrollView
import android.widget.TextView
import local.padbridge.client.mirror.MirrorQuality
import local.padbridge.client.protocol.ConnectionState
import local.padbridge.client.protocol.DisplayInfo

/**
 * The PadBridge menu: choose between showing the PC on this tablet (extended display) and
 * mirroring this tablet to a PC display (PROTOCOL.md §7.5). Opened from the corner button;
 * while a mirror runs it shows the mirror's state with Stop and Switch display.
 * Touches on it are consumed, so they never reach the PC.
 */
class MenuPanel(context: Context, private val actions: Actions) : ScrollView(context) {
    interface Actions {
        fun startMirror(display: DisplayInfo, quality: MirrorQuality)
        fun switchMirror(display: DisplayInfo)
        fun stopMirror()
        fun showVolume()
        fun disconnect()
        fun close()
    }

    /** What the menu shows; rebuilt from the service's state. */
    data class Model(
        val state: ConnectionState,
        val mirroring: Boolean,
        val mirrorDisplay: String = "",
        val mirrorQuality: MirrorQuality = MirrorQuality.BALANCED,
        val framesSent: Long = 0,
        val preferredDisplay: String? = null,
        val preferredQuality: MirrorQuality = MirrorQuality.BALANCED,
    )

    private val density = resources.displayMetrics.density
    private val body = LinearLayout(context).apply { orientation = LinearLayout.VERTICAL }
    private var selectedDisplay: String? = null
    private var selectedQuality: MirrorQuality? = null

    init {
        visibility = GONE
        isClickable = true
        val pad = dp(24)
        body.setPadding(pad, pad, pad, pad)
        background = GradientDrawable().apply {
            setColor(0xF0202124.toInt())
            cornerRadius = dp(24).toFloat()
        }
        addView(body)
    }

    fun show(model: Model) {
        visibility = VISIBLE
        render(model)
    }

    fun hide() {
        visibility = GONE
        selectedDisplay = null
        selectedQuality = null
    }

    fun render(model: Model) {
        if (visibility != VISIBLE) return
        body.removeAllViews()
        val connected = model.state as? ConnectionState.Connected
        if (model.mirroring) {
            renderMirroring(model, connected)
        } else {
            renderChoices(model, connected)
        }
        body.addView(row(
            button("PC volume", enabled = connected?.volume != null) { actions.showVolume() },
            button("Disconnect") { actions.disconnect() },
            button("Close") { actions.close() },
        ), spaced(24))
    }

    private fun renderMirroring(model: Model, connected: ConnectionState.Connected?) {
        val name = connected?.displays?.firstOrNull { it.id == model.mirrorDisplay }?.name ?: model.mirrorDisplay
        body.addView(title("Mirroring this tablet"))
        body.addView(text("Showing on: $name"), spaced(12))
        body.addView(text("${model.mirrorQuality.label} · ${model.framesSent} frames sent"), spaced(4))
        body.addView(text(mirrorStateText(connected), dim = true), spaced(4))
        body.addView(
            text("Leave PadBridge (Home button) to use your apps; they appear on the PC display.", dim = true),
            spaced(12),
        )
        body.addView(button("Stop mirroring", primary = true) { actions.stopMirror() }, spaced(16))
        val others = connected?.displays.orEmpty().filter { it.id != model.mirrorDisplay }
        if (others.isNotEmpty()) {
            body.addView(text("Switch to another PC display:"), spaced(20))
            for (d in others) body.addView(button(d.label) { actions.switchMirror(d) }, spaced(6))
        }
    }

    private fun renderChoices(model: Model, connected: ConnectionState.Connected?) {
        body.addView(title("PadBridge"))
        body.addView(text("Extended display: this tablet shows a PC screen (now)."), spaced(8))
        body.addView(text("Mirror this tablet to a PC display", bold = true), spaced(20))
        val canMirror = connected != null && "video.mirror" in connected.session.capabilities
        val displays = connected?.displays.orEmpty()
        when {
            connected == null -> body.addView(text("Waiting for the PC…", dim = true), spaced(8))
            !canMirror -> body.addView(text("The PC's PadBridge needs updating to mirror.", dim = true), spaced(8))
            displays.isEmpty() -> body.addView(text("No PC displays available.", dim = true), spaced(8))
        }
        if (!canMirror || displays.isEmpty()) return
        val chosen = selectedDisplay?.takeIf { id -> displays.any { it.id == id } }
            ?: model.preferredDisplay?.takeIf { id -> displays.any { it.id == id } }
            ?: displays.firstOrNull { it.isDefault }?.id ?: displays.first().id
        selectedDisplay = chosen
        val group = RadioGroup(context)
        for (d in displays) {
            group.addView(radio(d.label, d.id == chosen) { selectedDisplay = d.id })
        }
        body.addView(group, spaced(8))
        body.addView(text("Quality", bold = true), spaced(16))
        val quality = selectedQuality ?: model.preferredQuality
        selectedQuality = quality
        val qualities = RadioGroup(context)
        for (q in MirrorQuality.entries) {
            qualities.addView(radio(q.label, q == quality) { selectedQuality = q })
        }
        body.addView(qualities, spaced(8))
        body.addView(button("Start mirroring", primary = true) {
            val display = displays.firstOrNull { it.id == selectedDisplay } ?: return@button
            actions.startMirror(display, selectedQuality ?: MirrorQuality.BALANCED)
        }, spaced(16))
        body.addView(
            text("Android asks each time: tap \"Start now\" (choose \"Entire screen\" if offered).", dim = true),
            spaced(6),
        )
    }

    private fun mirrorStateText(connected: ConnectionState.Connected?): String {
        val m = connected?.mirror ?: return "Starting…"
        return when (m.state) {
            "starting" -> "Starting the PC window…" + if (m.detail.isNotEmpty()) " (${m.detail})" else ""
            "showing" -> "On screen at the PC"
            else -> m.detail.ifEmpty { m.state }
        }
    }

    private fun dp(v: Int) = (v * density).toInt()

    private fun spaced(top: Int) = LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(top) }

    private fun title(value: String) = TextView(context).apply {
        text = value
        textSize = 22f
        setTextColor(Color.WHITE)
        typeface = Typeface.DEFAULT_BOLD
    }

    private fun text(value: String, dim: Boolean = false, bold: Boolean = false) = TextView(context).apply {
        text = value
        textSize = 15f
        setTextColor(if (dim) 0xFFB0B0B0.toInt() else Color.WHITE)
        if (bold) typeface = Typeface.DEFAULT_BOLD
    }

    private fun radio(label: String, checked: Boolean, onPick: () -> Unit) = RadioButton(context).apply {
        id = View.generateViewId()
        text = label
        textSize = 15f
        setTextColor(Color.WHITE)
        isChecked = checked
        setOnCheckedChangeListener { _, on -> if (on) onPick() }
    }

    private fun button(label: String, primary: Boolean = false, enabled: Boolean = true, onClick: () -> Unit) =
        Button(context).apply {
            text = label
            isAllCaps = false
            isEnabled = enabled
            background.setTint(if (primary) 0xFF1A73E8.toInt() else 0xFF3C4043.toInt())
            setTextColor(Color.WHITE)
            setOnClickListener { onClick() }
        }

    private fun row(vararg views: View) = LinearLayout(context).apply {
        orientation = LinearLayout.HORIZONTAL
        gravity = Gravity.CENTER_VERTICAL
        for ((i, v) in views.withIndex()) {
            addView(v, LinearLayout.LayoutParams(0, -2, 1f).apply { if (i > 0) marginStart = dp(8) })
        }
    }
}
