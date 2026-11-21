package local.padbridge.client.protocol

import org.json.JSONObject

/** Integer rectangle in surface pixels (avoids android.graphics in JVM tests). */
data class Box(val x: Int, val y: Int, val w: Int, val h: Int)

/** Layout of the decoded video inside the app window (PROTOCOL.md §6). */
data class Geometry(
    val surfaceW: Int,
    val surfaceH: Int,
    val content: Box,
    val deviceRotation: Int,
    val densityDpi: Int,
) {
    fun toMessage(epoch: Long): JSONObject = JSONObject()
        .put("type", "geometry")
        .put("epoch", epoch)
        .put("surface", JSONObject().put("w", surfaceW).put("h", surfaceH))
        .put("content_rect", JSONObject().put("x", content.x).put("y", content.y).put("w", content.w).put("h", content.h))
        .put("device_rotation", deviceRotation)
        .put("video_rotation", 0)
        .put("insets", JSONObject().put("left", 0).put("top", 0).put("right", 0).put("bottom", 0))
        .put("density_dpi", densityDpi)

    companion object {
        /** Largest rectangle with the video's aspect ratio centred in the container (letterbox). */
        fun fit(containerW: Int, containerH: Int, videoW: Int, videoH: Int): Box {
            if (containerW <= 0 || containerH <= 0 || videoW <= 0 || videoH <= 0) return Box(0, 0, 1, 1)
            val byWidth = containerW.toLong() * videoH <= containerH.toLong() * videoW
            val w = if (byWidth) containerW else (containerH.toLong() * videoW / videoH).toInt()
            val h = if (byWidth) (containerW.toLong() * videoH / videoW).toInt() else containerH
            return Box((containerW - w) / 2, (containerH - h) / 2, maxOf(1, w), maxOf(1, h))
        }
    }
}
