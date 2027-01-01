package local.padbridge.client.ui.icons

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.graphics.vector.addPathNodes
import androidx.compose.ui.unit.dp

/** PadBridge's own drawings for its keyboard. */
object KeyIcons {
    val Shift by lazy { line("Shift", "M12 4 L4.5 12 H8.5 V19 H15.5 V12 H19.5 Z") }
    val CapsLock by lazy { line("CapsLock", "M12 2.5 L4.5 10.5 H8.5 V16.5 H15.5 V10.5 H19.5 Z M8.5 20.5 H15.5") }
    val Backspace by lazy { line("Backspace", "M8.5 5.5 H20.5 V18.5 H8.5 L3 12 Z M11.5 9.5 L16.5 14.5 M16.5 9.5 L11.5 14.5") }
    val Resize by lazy { line("Resize", "M10.5 5 H5 V10.5 M5 5 L19 19 M13.5 19 H19 V13.5") }
    val Mic by lazy { line("Mic", "M12 3.5 A2.5 2.5 0 0 1 14.5 6 V11 A2.5 2.5 0 0 1 9.5 11 V6 A2.5 2.5 0 0 1 12 3.5 Z M6 11 A6 6 0 0 0 18 11 M12 17 V20.5") }
    val Enter by lazy { line("Enter", "M19 6 V12.5 H5.5 M9.5 8.5 L5.5 12.5 L9.5 16.5") }

    private fun line(name: String, path: String): ImageVector = ImageVector.Builder(name, 24.dp, 24.dp, 24f, 24f).addPath(
        addPathNodes(path), stroke = SolidColor(Color.Black), strokeLineWidth = 2f, strokeLineCap = StrokeCap.Round, strokeLineJoin = StrokeJoin.Round,
    ).build()
}
