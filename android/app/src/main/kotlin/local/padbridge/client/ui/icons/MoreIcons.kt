/*
 * Copyright 2024 The Android Open Source Project
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *      http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */

// The Material icons PadBridge uses that are not in the small core library, copied from
// material-icons-extended 1.7.6. That library holds thousands more and made builds take minutes.
package local.padbridge.client.ui.icons

import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.materialIcon
import androidx.compose.material.icons.materialPath
import androidx.compose.ui.graphics.vector.ImageVector

val Icons.AutoMirrored.Rounded.OpenInNew: ImageVector by lazy {
    materialIcon(name = "AutoMirrored.Rounded.OpenInNew", autoMirror = true) {
        materialPath {
            moveTo(18.0f, 19.0f)
            horizontalLineTo(6.0f)
            curveToRelative(-0.55f, 0.0f, -1.0f, -0.45f, -1.0f, -1.0f)
            verticalLineTo(6.0f)
            curveToRelative(0.0f, -0.55f, 0.45f, -1.0f, 1.0f, -1.0f)
            horizontalLineToRelative(5.0f)
            curveToRelative(0.55f, 0.0f, 1.0f, -0.45f, 1.0f, -1.0f)
            reflectiveCurveToRelative(-0.45f, -1.0f, -1.0f, -1.0f)
            horizontalLineTo(5.0f)
            curveToRelative(-1.11f, 0.0f, -2.0f, 0.9f, -2.0f, 2.0f)
            verticalLineToRelative(14.0f)
            curveToRelative(0.0f, 1.1f, 0.9f, 2.0f, 2.0f, 2.0f)
            horizontalLineToRelative(14.0f)
            curveToRelative(1.1f, 0.0f, 2.0f, -0.9f, 2.0f, -2.0f)
            verticalLineToRelative(-6.0f)
            curveToRelative(0.0f, -0.55f, -0.45f, -1.0f, -1.0f, -1.0f)
            reflectiveCurveToRelative(-1.0f, 0.45f, -1.0f, 1.0f)
            verticalLineToRelative(5.0f)
            curveToRelative(0.0f, 0.55f, -0.45f, 1.0f, -1.0f, 1.0f)
            close()
            moveTo(14.0f, 4.0f)
            curveToRelative(0.0f, 0.55f, 0.45f, 1.0f, 1.0f, 1.0f)
            horizontalLineToRelative(2.59f)
            lineToRelative(-9.13f, 9.13f)
            curveToRelative(-0.39f, 0.39f, -0.39f, 1.02f, 0.0f, 1.41f)
            curveToRelative(0.39f, 0.39f, 1.02f, 0.39f, 1.41f, 0.0f)
            lineTo(19.0f, 6.41f)
            verticalLineTo(9.0f)
            curveToRelative(0.0f, 0.55f, 0.45f, 1.0f, 1.0f, 1.0f)
            reflectiveCurveToRelative(1.0f, -0.45f, 1.0f, -1.0f)
            verticalLineTo(4.0f)
            curveToRelative(0.0f, -0.55f, -0.45f, -1.0f, -1.0f, -1.0f)
            horizontalLineToRelative(-5.0f)
            curveToRelative(-0.55f, 0.0f, -1.0f, 0.45f, -1.0f, 1.0f)
            close()
        }
    }
}

val Icons.AutoMirrored.Rounded.VolumeOff: ImageVector by lazy {
    materialIcon(name = "AutoMirrored.Rounded.VolumeOff", autoMirror = true) {
        materialPath {
            moveTo(3.63f, 3.63f)
            curveToRelative(-0.39f, 0.39f, -0.39f, 1.02f, 0.0f, 1.41f)
            lineTo(7.29f, 8.7f)
            lineTo(7.0f, 9.0f)
            lineTo(4.0f, 9.0f)
            curveToRelative(-0.55f, 0.0f, -1.0f, 0.45f, -1.0f, 1.0f)
            verticalLineToRelative(4.0f)
            curveToRelative(0.0f, 0.55f, 0.45f, 1.0f, 1.0f, 1.0f)
            horizontalLineToRelative(3.0f)
            lineToRelative(3.29f, 3.29f)
            curveToRelative(0.63f, 0.63f, 1.71f, 0.18f, 1.71f, -0.71f)
            verticalLineToRelative(-4.17f)
            lineToRelative(4.18f, 4.18f)
            curveToRelative(-0.49f, 0.37f, -1.02f, 0.68f, -1.6f, 0.91f)
            curveToRelative(-0.36f, 0.15f, -0.58f, 0.53f, -0.58f, 0.92f)
            curveToRelative(0.0f, 0.72f, 0.73f, 1.18f, 1.39f, 0.91f)
            curveToRelative(0.8f, -0.33f, 1.55f, -0.77f, 2.22f, -1.31f)
            lineToRelative(1.34f, 1.34f)
            curveToRelative(0.39f, 0.39f, 1.02f, 0.39f, 1.41f, 0.0f)
            curveToRelative(0.39f, -0.39f, 0.39f, -1.02f, 0.0f, -1.41f)
            lineTo(5.05f, 3.63f)
            curveToRelative(-0.39f, -0.39f, -1.02f, -0.39f, -1.42f, 0.0f)
            close()
            moveTo(19.0f, 12.0f)
            curveToRelative(0.0f, 0.82f, -0.15f, 1.61f, -0.41f, 2.34f)
            lineToRelative(1.53f, 1.53f)
            curveToRelative(0.56f, -1.17f, 0.88f, -2.48f, 0.88f, -3.87f)
            curveToRelative(0.0f, -3.83f, -2.4f, -7.11f, -5.78f, -8.4f)
            curveToRelative(-0.59f, -0.23f, -1.22f, 0.23f, -1.22f, 0.86f)
            verticalLineToRelative(0.19f)
            curveToRelative(0.0f, 0.38f, 0.25f, 0.71f, 0.61f, 0.85f)
            curveTo(17.18f, 6.54f, 19.0f, 9.06f, 19.0f, 12.0f)
            close()
            moveTo(10.29f, 5.71f)
            lineToRelative(-0.17f, 0.17f)
            lineTo(12.0f, 7.76f)
            lineTo(12.0f, 6.41f)
            curveToRelative(0.0f, -0.89f, -1.08f, -1.33f, -1.71f, -0.7f)
            close()
            moveTo(16.5f, 12.0f)
            curveToRelative(0.0f, -1.77f, -1.02f, -3.29f, -2.5f, -4.03f)
            verticalLineToRelative(1.79f)
            lineToRelative(2.48f, 2.48f)
            curveToRelative(0.01f, -0.08f, 0.02f, -0.16f, 0.02f, -0.24f)
            close()
        }
    }
}

val Icons.AutoMirrored.Rounded.VolumeUp: ImageVector by lazy {
    materialIcon(name = "AutoMirrored.Rounded.VolumeUp", autoMirror = true) {
        materialPath {
            moveTo(3.0f, 10.0f)
            verticalLineToRelative(4.0f)
            curveToRelative(0.0f, 0.55f, 0.45f, 1.0f, 1.0f, 1.0f)
            horizontalLineToRelative(3.0f)
            lineToRelative(3.29f, 3.29f)
            curveToRelative(0.63f, 0.63f, 1.71f, 0.18f, 1.71f, -0.71f)
            lineTo(12.0f, 6.41f)
            curveToRelative(0.0f, -0.89f, -1.08f, -1.34f, -1.71f, -0.71f)
            lineTo(7.0f, 9.0f)
            lineTo(4.0f, 9.0f)
            curveToRelative(-0.55f, 0.0f, -1.0f, 0.45f, -1.0f, 1.0f)
            close()
            moveTo(16.5f, 12.0f)
            curveToRelative(0.0f, -1.77f, -1.02f, -3.29f, -2.5f, -4.03f)
            verticalLineToRelative(8.05f)
            curveToRelative(1.48f, -0.73f, 2.5f, -2.25f, 2.5f, -4.02f)
            close()
            moveTo(14.0f, 4.45f)
            verticalLineToRelative(0.2f)
            curveToRelative(0.0f, 0.38f, 0.25f, 0.71f, 0.6f, 0.85f)
            curveTo(17.18f, 6.53f, 19.0f, 9.06f, 19.0f, 12.0f)
            reflectiveCurveToRelative(-1.82f, 5.47f, -4.4f, 6.5f)
            curveToRelative(-0.36f, 0.14f, -0.6f, 0.47f, -0.6f, 0.85f)
            verticalLineToRelative(0.2f)
            curveToRelative(0.0f, 0.63f, 0.63f, 1.07f, 1.21f, 0.85f)
            curveTo(18.6f, 19.11f, 21.0f, 15.84f, 21.0f, 12.0f)
            reflectiveCurveToRelative(-2.4f, -7.11f, -5.79f, -8.4f)
            curveToRelative(-0.58f, -0.23f, -1.21f, 0.22f, -1.21f, 0.85f)
            close()
        }
    }
}

val Icons.Rounded.Apps: ImageVector by lazy {
    materialIcon(name = "Rounded.Apps") {
        materialPath {
            moveTo(4.0f, 8.0f)
            horizontalLineToRelative(4.0f)
            lineTo(8.0f, 4.0f)
            lineTo(4.0f, 4.0f)
            verticalLineToRelative(4.0f)
            close()
            moveTo(10.0f, 20.0f)
            horizontalLineToRelative(4.0f)
            verticalLineToRelative(-4.0f)
            horizontalLineToRelative(-4.0f)
            verticalLineToRelative(4.0f)
            close()
            moveTo(4.0f, 20.0f)
            horizontalLineToRelative(4.0f)
            verticalLineToRelative(-4.0f)
            lineTo(4.0f, 16.0f)
            verticalLineToRelative(4.0f)
            close()
            moveTo(4.0f, 14.0f)
            horizontalLineToRelative(4.0f)
            verticalLineToRelative(-4.0f)
            lineTo(4.0f, 10.0f)
            verticalLineToRelative(4.0f)
            close()
            moveTo(10.0f, 14.0f)
            horizontalLineToRelative(4.0f)
            verticalLineToRelative(-4.0f)
            horizontalLineToRelative(-4.0f)
            verticalLineToRelative(4.0f)
            close()
            moveTo(16.0f, 4.0f)
            verticalLineToRelative(4.0f)
            horizontalLineToRelative(4.0f)
            lineTo(20.0f, 4.0f)
            horizontalLineToRelative(-4.0f)
            close()
            moveTo(10.0f, 8.0f)
            horizontalLineToRelative(4.0f)
            lineTo(14.0f, 4.0f)
            horizontalLineToRelative(-4.0f)
            verticalLineToRelative(4.0f)
            close()
            moveTo(16.0f, 14.0f)
            horizontalLineToRelative(4.0f)
            verticalLineToRelative(-4.0f)
            horizontalLineToRelative(-4.0f)
            verticalLineToRelative(4.0f)
            close()
            moveTo(16.0f, 20.0f)
            horizontalLineToRelative(4.0f)
            verticalLineToRelative(-4.0f)
            horizontalLineToRelative(-4.0f)
            verticalLineToRelative(4.0f)
            close()
        }
    }
}

val Icons.Rounded.Bluetooth: ImageVector by lazy {
    materialIcon(name = "Rounded.Bluetooth") {
        materialPath {
            moveTo(17.0f, 7.0f)
            lineToRelative(-4.29f, -4.29f)
            curveToRelative(-0.63f, -0.63f, -1.71f, -0.19f, -1.71f, 0.7f)
            verticalLineToRelative(6.18f)
            lineTo(7.11f, 5.7f)
            curveToRelative(-0.39f, -0.39f, -1.02f, -0.39f, -1.41f, 0.0f)
            curveToRelative(-0.39f, 0.39f, -0.39f, 1.02f, 0.0f, 1.41f)
            lineTo(10.59f, 12.0f)
            lineTo(5.7f, 16.89f)
            curveToRelative(-0.39f, 0.39f, -0.39f, 1.02f, 0.0f, 1.41f)
            curveToRelative(0.39f, 0.39f, 1.02f, 0.39f, 1.41f, 0.0f)
            lineTo(11.0f, 14.41f)
            verticalLineToRelative(6.18f)
            curveToRelative(0.0f, 0.89f, 1.08f, 1.34f, 1.71f, 0.71f)
            lineTo(17.0f, 17.0f)
            curveToRelative(0.39f, -0.39f, 0.39f, -1.02f, 0.0f, -1.41f)
            lineTo(13.41f, 12.0f)
            lineTo(17.0f, 8.42f)
            curveToRelative(0.39f, -0.39f, 0.39f, -1.03f, 0.0f, -1.42f)
            close()
            moveTo(13.0f, 5.83f)
            lineToRelative(1.88f, 1.88f)
            lineTo(13.0f, 9.59f)
            lineTo(13.0f, 5.83f)
            close()
            moveTo(14.88f, 16.29f)
            lineTo(13.0f, 18.17f)
            verticalLineToRelative(-3.76f)
            lineToRelative(1.88f, 1.88f)
            close()
        }
    }
}

val Icons.Rounded.Cast: ImageVector by lazy {
    materialIcon(name = "Rounded.Cast") {
        materialPath {
            moveTo(21.0f, 3.0f)
            lineTo(3.0f, 3.0f)
            curveToRelative(-1.1f, 0.0f, -2.0f, 0.9f, -2.0f, 2.0f)
            verticalLineToRelative(2.0f)
            curveToRelative(0.0f, 0.55f, 0.45f, 1.0f, 1.0f, 1.0f)
            reflectiveCurveToRelative(1.0f, -0.45f, 1.0f, -1.0f)
            lineTo(3.0f, 6.0f)
            curveToRelative(0.0f, -0.55f, 0.45f, -1.0f, 1.0f, -1.0f)
            horizontalLineToRelative(16.0f)
            curveToRelative(0.55f, 0.0f, 1.0f, 0.45f, 1.0f, 1.0f)
            verticalLineToRelative(12.0f)
            curveToRelative(0.0f, 0.55f, -0.45f, 1.0f, -1.0f, 1.0f)
            horizontalLineToRelative(-5.0f)
            curveToRelative(-0.55f, 0.0f, -1.0f, 0.45f, -1.0f, 1.0f)
            reflectiveCurveToRelative(0.45f, 1.0f, 1.0f, 1.0f)
            horizontalLineToRelative(6.0f)
            curveToRelative(1.1f, 0.0f, 2.0f, -0.9f, 2.0f, -2.0f)
            lineTo(23.0f, 5.0f)
            curveToRelative(0.0f, -1.1f, -0.9f, -2.0f, -2.0f, -2.0f)
            close()
            moveTo(2.14f, 14.09f)
            curveToRelative(-0.6f, -0.1f, -1.14f, 0.39f, -1.14f, 1.0f)
            curveToRelative(0.0f, 0.49f, 0.36f, 0.9f, 0.85f, 0.98f)
            curveToRelative(2.08f, 0.36f, 3.72f, 2.0f, 4.08f, 4.08f)
            curveToRelative(0.08f, 0.49f, 0.49f, 0.85f, 0.98f, 0.85f)
            curveToRelative(0.61f, 0.0f, 1.09f, -0.54f, 1.0f, -1.14f)
            curveToRelative(-0.48f, -2.96f, -2.82f, -5.29f, -5.77f, -5.77f)
            close()
            moveTo(1.0f, 18.0f)
            verticalLineToRelative(3.0f)
            horizontalLineToRelative(3.0f)
            curveToRelative(0.0f, -1.66f, -1.34f, -3.0f, -3.0f, -3.0f)
            close()
            moveTo(2.1f, 10.05f)
            curveToRelative(-0.59f, -0.05f, -1.1f, 0.41f, -1.1f, 1.0f)
            curveToRelative(0.0f, 0.51f, 0.38f, 0.94f, 0.88f, 0.99f)
            curveToRelative(4.27f, 0.41f, 7.67f, 3.81f, 8.08f, 8.08f)
            curveToRelative(0.05f, 0.5f, 0.48f, 0.87f, 0.99f, 0.87f)
            curveToRelative(0.6f, 0.0f, 1.06f, -0.52f, 1.0f, -1.11f)
            curveToRelative(-0.53f, -5.19f, -4.66f, -9.31f, -9.85f, -9.83f)
            close()
        }
    }
}

val Icons.Rounded.Computer: ImageVector by lazy {
    materialIcon(name = "Rounded.Computer") {
        materialPath {
            moveTo(20.0f, 18.0f)
            curveToRelative(1.1f, 0.0f, 1.99f, -0.9f, 1.99f, -2.0f)
            lineTo(22.0f, 6.0f)
            curveToRelative(0.0f, -1.1f, -0.9f, -2.0f, -2.0f, -2.0f)
            horizontalLineTo(4.0f)
            curveToRelative(-1.1f, 0.0f, -2.0f, 0.9f, -2.0f, 2.0f)
            verticalLineToRelative(10.0f)
            curveToRelative(0.0f, 1.1f, 0.9f, 2.0f, 2.0f, 2.0f)
            horizontalLineTo(1.0f)
            curveToRelative(-0.55f, 0.0f, -1.0f, 0.45f, -1.0f, 1.0f)
            reflectiveCurveToRelative(0.45f, 1.0f, 1.0f, 1.0f)
            horizontalLineToRelative(22.0f)
            curveToRelative(0.55f, 0.0f, 1.0f, -0.45f, 1.0f, -1.0f)
            reflectiveCurveToRelative(-0.45f, -1.0f, -1.0f, -1.0f)
            horizontalLineToRelative(-3.0f)
            close()
            moveTo(5.0f, 6.0f)
            horizontalLineToRelative(14.0f)
            curveToRelative(0.55f, 0.0f, 1.0f, 0.45f, 1.0f, 1.0f)
            verticalLineToRelative(8.0f)
            curveToRelative(0.0f, 0.55f, -0.45f, 1.0f, -1.0f, 1.0f)
            horizontalLineTo(5.0f)
            curveToRelative(-0.55f, 0.0f, -1.0f, -0.45f, -1.0f, -1.0f)
            verticalLineTo(7.0f)
            curveToRelative(0.0f, -0.55f, 0.45f, -1.0f, 1.0f, -1.0f)
            close()
        }
    }
}

val Icons.Rounded.DesktopWindows: ImageVector by lazy {
    materialIcon(name = "Rounded.DesktopWindows") {
        materialPath {
            moveTo(21.0f, 2.0f)
            lineTo(3.0f, 2.0f)
            curveToRelative(-1.1f, 0.0f, -2.0f, 0.9f, -2.0f, 2.0f)
            verticalLineToRelative(12.0f)
            curveToRelative(0.0f, 1.1f, 0.9f, 2.0f, 2.0f, 2.0f)
            horizontalLineToRelative(7.0f)
            verticalLineToRelative(2.0f)
            lineTo(9.0f, 20.0f)
            curveToRelative(-0.55f, 0.0f, -1.0f, 0.45f, -1.0f, 1.0f)
            reflectiveCurveToRelative(0.45f, 1.0f, 1.0f, 1.0f)
            horizontalLineToRelative(6.0f)
            curveToRelative(0.55f, 0.0f, 1.0f, -0.45f, 1.0f, -1.0f)
            reflectiveCurveToRelative(-0.45f, -1.0f, -1.0f, -1.0f)
            horizontalLineToRelative(-1.0f)
            verticalLineToRelative(-2.0f)
            horizontalLineToRelative(7.0f)
            curveToRelative(1.1f, 0.0f, 2.0f, -0.9f, 2.0f, -2.0f)
            lineTo(23.0f, 4.0f)
            curveToRelative(0.0f, -1.1f, -0.9f, -2.0f, -2.0f, -2.0f)
            close()
            moveTo(20.0f, 16.0f)
            lineTo(4.0f, 16.0f)
            curveToRelative(-0.55f, 0.0f, -1.0f, -0.45f, -1.0f, -1.0f)
            lineTo(3.0f, 5.0f)
            curveToRelative(0.0f, -0.55f, 0.45f, -1.0f, 1.0f, -1.0f)
            horizontalLineToRelative(16.0f)
            curveToRelative(0.55f, 0.0f, 1.0f, 0.45f, 1.0f, 1.0f)
            verticalLineToRelative(10.0f)
            curveToRelative(0.0f, 0.55f, -0.45f, 1.0f, -1.0f, 1.0f)
            close()
        }
    }
}

val Icons.Rounded.Devices: ImageVector by lazy {
    materialIcon(name = "Rounded.Devices") {
        materialPath {
            moveTo(4.0f, 7.0f)
            curveToRelative(0.0f, -0.55f, 0.45f, -1.0f, 1.0f, -1.0f)
            horizontalLineToRelative(16.0f)
            curveToRelative(0.55f, 0.0f, 1.0f, -0.45f, 1.0f, -1.0f)
            reflectiveCurveToRelative(-0.45f, -1.0f, -1.0f, -1.0f)
            lineTo(4.0f, 4.0f)
            curveToRelative(-1.1f, 0.0f, -2.0f, 0.9f, -2.0f, 2.0f)
            verticalLineToRelative(11.0f)
            horizontalLineToRelative(-0.5f)
            curveToRelative(-0.83f, 0.0f, -1.5f, 0.67f, -1.5f, 1.5f)
            reflectiveCurveTo(0.67f, 20.0f, 1.5f, 20.0f)
            lineTo(14.0f, 20.0f)
            verticalLineToRelative(-3.0f)
            lineTo(4.0f, 17.0f)
            lineTo(4.0f, 7.0f)
            close()
            moveTo(23.0f, 8.0f)
            horizontalLineToRelative(-6.0f)
            curveToRelative(-0.55f, 0.0f, -1.0f, 0.45f, -1.0f, 1.0f)
            verticalLineToRelative(10.0f)
            curveToRelative(0.0f, 0.55f, 0.45f, 1.0f, 1.0f, 1.0f)
            horizontalLineToRelative(6.0f)
            curveToRelative(0.55f, 0.0f, 1.0f, -0.45f, 1.0f, -1.0f)
            lineTo(24.0f, 9.0f)
            curveToRelative(0.0f, -0.55f, -0.45f, -1.0f, -1.0f, -1.0f)
            close()
            moveTo(22.0f, 17.0f)
            horizontalLineToRelative(-4.0f)
            verticalLineToRelative(-7.0f)
            horizontalLineToRelative(4.0f)
            verticalLineToRelative(7.0f)
            close()
        }
    }
}

val Icons.Rounded.History: ImageVector by lazy {
    materialIcon(name = "Rounded.History") {
        materialPath {
            moveTo(13.26f, 3.0f)
            curveTo(8.17f, 2.86f, 4.0f, 6.95f, 4.0f, 12.0f)
            lineTo(2.21f, 12.0f)
            curveToRelative(-0.45f, 0.0f, -0.67f, 0.54f, -0.35f, 0.85f)
            lineToRelative(2.79f, 2.8f)
            curveToRelative(0.2f, 0.2f, 0.51f, 0.2f, 0.71f, 0.0f)
            lineToRelative(2.79f, -2.8f)
            curveToRelative(0.31f, -0.31f, 0.09f, -0.85f, -0.36f, -0.85f)
            lineTo(6.0f, 12.0f)
            curveToRelative(0.0f, -3.9f, 3.18f, -7.05f, 7.1f, -7.0f)
            curveToRelative(3.72f, 0.05f, 6.85f, 3.18f, 6.9f, 6.9f)
            curveToRelative(0.05f, 3.91f, -3.1f, 7.1f, -7.0f, 7.1f)
            curveToRelative(-1.61f, 0.0f, -3.1f, -0.55f, -4.28f, -1.48f)
            curveToRelative(-0.4f, -0.31f, -0.96f, -0.28f, -1.32f, 0.08f)
            curveToRelative(-0.42f, 0.42f, -0.39f, 1.13f, 0.08f, 1.49f)
            curveTo(9.0f, 20.29f, 10.91f, 21.0f, 13.0f, 21.0f)
            curveToRelative(5.05f, 0.0f, 9.14f, -4.17f, 9.0f, -9.26f)
            curveToRelative(-0.13f, -4.69f, -4.05f, -8.61f, -8.74f, -8.74f)
            close()
            moveTo(12.75f, 8.0f)
            curveToRelative(-0.41f, 0.0f, -0.75f, 0.34f, -0.75f, 0.75f)
            verticalLineToRelative(3.68f)
            curveToRelative(0.0f, 0.35f, 0.19f, 0.68f, 0.49f, 0.86f)
            lineToRelative(3.12f, 1.85f)
            curveToRelative(0.36f, 0.21f, 0.82f, 0.09f, 1.03f, -0.26f)
            curveToRelative(0.21f, -0.36f, 0.09f, -0.82f, -0.26f, -1.03f)
            lineToRelative(-2.88f, -1.71f)
            verticalLineToRelative(-3.4f)
            curveToRelative(0.0f, -0.4f, -0.34f, -0.74f, -0.75f, -0.74f)
            close()
        }
    }
}

val Icons.Rounded.Laptop: ImageVector by lazy {
    materialIcon(name = "Rounded.Laptop") {
        materialPath {
            moveTo(20.0f, 18.0f)
            curveToRelative(1.1f, 0.0f, 2.0f, -0.9f, 2.0f, -2.0f)
            verticalLineTo(6.0f)
            curveToRelative(0.0f, -1.1f, -0.9f, -2.0f, -2.0f, -2.0f)
            horizontalLineTo(4.0f)
            curveToRelative(-1.1f, 0.0f, -2.0f, 0.9f, -2.0f, 2.0f)
            verticalLineToRelative(10.0f)
            curveToRelative(0.0f, 1.1f, 0.9f, 2.0f, 2.0f, 2.0f)
            horizontalLineTo(1.0f)
            curveToRelative(-0.55f, 0.0f, -1.0f, 0.45f, -1.0f, 1.0f)
            reflectiveCurveToRelative(0.45f, 1.0f, 1.0f, 1.0f)
            horizontalLineToRelative(22.0f)
            curveToRelative(0.55f, 0.0f, 1.0f, -0.45f, 1.0f, -1.0f)
            reflectiveCurveToRelative(-0.45f, -1.0f, -1.0f, -1.0f)
            horizontalLineToRelative(-3.0f)
            close()
            moveTo(5.0f, 6.0f)
            horizontalLineToRelative(14.0f)
            curveToRelative(0.55f, 0.0f, 1.0f, 0.45f, 1.0f, 1.0f)
            verticalLineToRelative(8.0f)
            curveToRelative(0.0f, 0.55f, -0.45f, 1.0f, -1.0f, 1.0f)
            horizontalLineTo(5.0f)
            curveToRelative(-0.55f, 0.0f, -1.0f, -0.45f, -1.0f, -1.0f)
            verticalLineTo(7.0f)
            curveToRelative(0.0f, -0.55f, 0.45f, -1.0f, 1.0f, -1.0f)
            close()
        }
    }
}

val Icons.Rounded.LinkOff: ImageVector by lazy {
    materialIcon(name = "Rounded.LinkOff") {
        materialPath {
            moveTo(14.0f, 9.0f)
            horizontalLineToRelative(2.87f)
            curveToRelative(1.46f, 0.0f, 2.8f, 0.98f, 3.08f, 2.42f)
            curveToRelative(0.31f, 1.64f, -0.74f, 3.11f, -2.22f, 3.48f)
            lineToRelative(1.53f, 1.53f)
            curveToRelative(1.77f, -0.91f, 2.95f, -2.82f, 2.7f, -5.01f)
            curveTo(21.68f, 8.86f, 19.37f, 7.0f, 16.79f, 7.0f)
            horizontalLineTo(14.0f)
            curveToRelative(-0.55f, 0.0f, -1.0f, 0.45f, -1.0f, 1.0f)
            curveTo(13.0f, 8.55f, 13.45f, 9.0f, 14.0f, 9.0f)
            close()
            moveTo(3.51f, 3.51f)
            curveToRelative(-0.39f, -0.39f, -1.02f, -0.39f, -1.41f, 0.0f)
            curveToRelative(-0.39f, 0.39f, -0.39f, 1.02f, 0.0f, 1.41f)
            lineToRelative(2.64f, 2.64f)
            curveToRelative(-1.77f, 0.91f, -2.95f, 2.82f, -2.7f, 5.01f)
            curveTo(2.32f, 15.14f, 4.63f, 17.0f, 7.21f, 17.0f)
            horizontalLineTo(10.0f)
            curveToRelative(0.55f, 0.0f, 1.0f, -0.45f, 1.0f, -1.0f)
            curveToRelative(0.0f, -0.55f, -0.45f, -1.0f, -1.0f, -1.0f)
            horizontalLineTo(7.13f)
            curveToRelative(-1.46f, 0.0f, -2.8f, -0.98f, -3.08f, -2.42f)
            curveTo(3.74f, 10.94f, 4.8f, 9.47f, 6.27f, 9.1f)
            lineToRelative(2.12f, 2.12f)
            curveTo(8.16f, 11.41f, 8.0f, 11.68f, 8.0f, 12.0f)
            curveToRelative(0.0f, 0.55f, 0.45f, 1.0f, 1.0f, 1.0f)
            horizontalLineToRelative(1.17f)
            lineToRelative(8.9f, 8.9f)
            curveToRelative(0.39f, 0.39f, 1.02f, 0.39f, 1.41f, 0.0f)
            curveToRelative(0.39f, -0.39f, 0.39f, -1.02f, 0.0f, -1.41f)
            lineTo(3.51f, 3.51f)
            close()
            moveTo(14.0f, 11.0f)
            lineToRelative(1.71f, 1.71f)
            curveTo(15.89f, 12.53f, 16.0f, 12.28f, 16.0f, 12.0f)
            curveToRelative(0.0f, -0.55f, -0.45f, -1.0f, -1.0f, -1.0f)
            horizontalLineTo(14.0f)
            close()
        }
    }
}

val Icons.Rounded.Mouse: ImageVector by lazy {
    materialIcon(name = "Rounded.Mouse") {
        materialPath {
            moveTo(13.0f, 1.07f)
            lineTo(13.0f, 9.0f)
            horizontalLineToRelative(7.0f)
            curveToRelative(0.0f, -4.08f, -3.05f, -7.44f, -7.0f, -7.93f)
            close()
            moveTo(4.0f, 15.0f)
            curveToRelative(0.0f, 4.42f, 3.58f, 8.0f, 8.0f, 8.0f)
            reflectiveCurveToRelative(8.0f, -3.58f, 8.0f, -8.0f)
            verticalLineToRelative(-4.0f)
            lineTo(4.0f, 11.0f)
            verticalLineToRelative(4.0f)
            close()
            moveTo(11.0f, 1.07f)
            curveTo(7.05f, 1.56f, 4.0f, 4.92f, 4.0f, 9.0f)
            horizontalLineToRelative(7.0f)
            lineTo(11.0f, 1.07f)
            close()
        }
    }
}

val Icons.Rounded.Speaker: ImageVector by lazy {
    materialIcon(name = "Rounded.Speaker") {
        materialPath {
            moveTo(17.0f, 2.0f)
            lineTo(7.0f, 2.0f)
            curveToRelative(-1.1f, 0.0f, -2.0f, 0.9f, -2.0f, 2.0f)
            verticalLineToRelative(16.0f)
            curveToRelative(0.0f, 1.1f, 0.9f, 1.99f, 2.0f, 1.99f)
            lineTo(17.0f, 22.0f)
            curveToRelative(1.1f, 0.0f, 2.0f, -0.9f, 2.0f, -2.0f)
            lineTo(19.0f, 4.0f)
            curveToRelative(0.0f, -1.1f, -0.9f, -2.0f, -2.0f, -2.0f)
            close()
            moveTo(12.0f, 4.0f)
            curveToRelative(1.1f, 0.0f, 2.0f, 0.9f, 2.0f, 2.0f)
            reflectiveCurveToRelative(-0.9f, 2.0f, -2.0f, 2.0f)
            curveToRelative(-1.11f, 0.0f, -2.0f, -0.9f, -2.0f, -2.0f)
            reflectiveCurveToRelative(0.89f, -2.0f, 2.0f, -2.0f)
            close()
            moveTo(12.0f, 20.0f)
            curveToRelative(-2.76f, 0.0f, -5.0f, -2.24f, -5.0f, -5.0f)
            reflectiveCurveToRelative(2.24f, -5.0f, 5.0f, -5.0f)
            reflectiveCurveToRelative(5.0f, 2.24f, 5.0f, 5.0f)
            reflectiveCurveToRelative(-2.24f, 5.0f, -5.0f, 5.0f)
            close()
            moveTo(12.0f, 12.0f)
            curveToRelative(-1.66f, 0.0f, -3.0f, 1.34f, -3.0f, 3.0f)
            reflectiveCurveToRelative(1.34f, 3.0f, 3.0f, 3.0f)
            reflectiveCurveToRelative(3.0f, -1.34f, 3.0f, -3.0f)
            reflectiveCurveToRelative(-1.34f, -3.0f, -3.0f, -3.0f)
            close()
        }
    }
}

val Icons.Rounded.Stop: ImageVector by lazy {
    materialIcon(name = "Rounded.Stop") {
        materialPath {
            moveTo(8.0f, 6.0f)
            horizontalLineToRelative(8.0f)
            curveToRelative(1.1f, 0.0f, 2.0f, 0.9f, 2.0f, 2.0f)
            verticalLineToRelative(8.0f)
            curveToRelative(0.0f, 1.1f, -0.9f, 2.0f, -2.0f, 2.0f)
            horizontalLineTo(8.0f)
            curveToRelative(-1.1f, 0.0f, -2.0f, -0.9f, -2.0f, -2.0f)
            verticalLineTo(8.0f)
            curveToRelative(0.0f, -1.1f, 0.9f, -2.0f, 2.0f, -2.0f)
            close()
        }
    }
}

val Icons.Rounded.TabletAndroid: ImageVector by lazy {
    materialIcon(name = "Rounded.TabletAndroid") {
        materialPath {
            moveTo(18.0f, 0.0f)
            lineTo(6.0f, 0.0f)
            curveTo(4.34f, 0.0f, 3.0f, 1.34f, 3.0f, 3.0f)
            verticalLineToRelative(18.0f)
            curveToRelative(0.0f, 1.66f, 1.34f, 3.0f, 3.0f, 3.0f)
            horizontalLineToRelative(12.0f)
            curveToRelative(1.66f, 0.0f, 3.0f, -1.34f, 3.0f, -3.0f)
            lineTo(21.0f, 3.0f)
            curveToRelative(0.0f, -1.66f, -1.34f, -3.0f, -3.0f, -3.0f)
            close()
            moveTo(13.5f, 22.0f)
            horizontalLineToRelative(-3.0f)
            curveToRelative(-0.28f, 0.0f, -0.5f, -0.22f, -0.5f, -0.5f)
            reflectiveCurveToRelative(0.22f, -0.5f, 0.5f, -0.5f)
            horizontalLineToRelative(3.0f)
            curveToRelative(0.28f, 0.0f, 0.5f, 0.22f, 0.5f, 0.5f)
            reflectiveCurveToRelative(-0.22f, 0.5f, -0.5f, 0.5f)
            close()
            moveTo(19.25f, 19.0f)
            lineTo(4.75f, 19.0f)
            lineTo(4.75f, 3.0f)
            horizontalLineToRelative(14.5f)
            verticalLineToRelative(16.0f)
            close()
        }
    }
}

val Icons.Rounded.Tune: ImageVector by lazy {
    materialIcon(name = "Rounded.Tune") {
        materialPath {
            moveTo(3.0f, 18.0f)
            curveToRelative(0.0f, 0.55f, 0.45f, 1.0f, 1.0f, 1.0f)
            horizontalLineToRelative(5.0f)
            verticalLineToRelative(-2.0f)
            lineTo(4.0f, 17.0f)
            curveToRelative(-0.55f, 0.0f, -1.0f, 0.45f, -1.0f, 1.0f)
            close()
            moveTo(3.0f, 6.0f)
            curveToRelative(0.0f, 0.55f, 0.45f, 1.0f, 1.0f, 1.0f)
            horizontalLineToRelative(9.0f)
            lineTo(13.0f, 5.0f)
            lineTo(4.0f, 5.0f)
            curveToRelative(-0.55f, 0.0f, -1.0f, 0.45f, -1.0f, 1.0f)
            close()
            moveTo(13.0f, 20.0f)
            verticalLineToRelative(-1.0f)
            horizontalLineToRelative(7.0f)
            curveToRelative(0.55f, 0.0f, 1.0f, -0.45f, 1.0f, -1.0f)
            reflectiveCurveToRelative(-0.45f, -1.0f, -1.0f, -1.0f)
            horizontalLineToRelative(-7.0f)
            verticalLineToRelative(-1.0f)
            curveToRelative(0.0f, -0.55f, -0.45f, -1.0f, -1.0f, -1.0f)
            reflectiveCurveToRelative(-1.0f, 0.45f, -1.0f, 1.0f)
            verticalLineToRelative(4.0f)
            curveToRelative(0.0f, 0.55f, 0.45f, 1.0f, 1.0f, 1.0f)
            reflectiveCurveToRelative(1.0f, -0.45f, 1.0f, -1.0f)
            close()
            moveTo(7.0f, 10.0f)
            verticalLineToRelative(1.0f)
            lineTo(4.0f, 11.0f)
            curveToRelative(-0.55f, 0.0f, -1.0f, 0.45f, -1.0f, 1.0f)
            reflectiveCurveToRelative(0.45f, 1.0f, 1.0f, 1.0f)
            horizontalLineToRelative(3.0f)
            verticalLineToRelative(1.0f)
            curveToRelative(0.0f, 0.55f, 0.45f, 1.0f, 1.0f, 1.0f)
            reflectiveCurveToRelative(1.0f, -0.45f, 1.0f, -1.0f)
            verticalLineToRelative(-4.0f)
            curveToRelative(0.0f, -0.55f, -0.45f, -1.0f, -1.0f, -1.0f)
            reflectiveCurveToRelative(-1.0f, 0.45f, -1.0f, 1.0f)
            close()
            moveTo(21.0f, 12.0f)
            curveToRelative(0.0f, -0.55f, -0.45f, -1.0f, -1.0f, -1.0f)
            horizontalLineToRelative(-9.0f)
            verticalLineToRelative(2.0f)
            horizontalLineToRelative(9.0f)
            curveToRelative(0.55f, 0.0f, 1.0f, -0.45f, 1.0f, -1.0f)
            close()
            moveTo(16.0f, 9.0f)
            curveToRelative(0.55f, 0.0f, 1.0f, -0.45f, 1.0f, -1.0f)
            lineTo(17.0f, 7.0f)
            horizontalLineToRelative(3.0f)
            curveToRelative(0.55f, 0.0f, 1.0f, -0.45f, 1.0f, -1.0f)
            reflectiveCurveToRelative(-0.45f, -1.0f, -1.0f, -1.0f)
            horizontalLineToRelative(-3.0f)
            lineTo(17.0f, 4.0f)
            curveToRelative(0.0f, -0.55f, -0.45f, -1.0f, -1.0f, -1.0f)
            reflectiveCurveToRelative(-1.0f, 0.45f, -1.0f, 1.0f)
            verticalLineToRelative(4.0f)
            curveToRelative(0.0f, 0.55f, 0.45f, 1.0f, 1.0f, 1.0f)
            close()
        }
    }
}

val Icons.Rounded.Tv: ImageVector by lazy {
    materialIcon(name = "Rounded.Tv") {
        materialPath {
            moveTo(21.0f, 3.0f)
            lineTo(3.0f, 3.0f)
            curveToRelative(-1.1f, 0.0f, -2.0f, 0.9f, -2.0f, 2.0f)
            verticalLineToRelative(12.0f)
            curveToRelative(0.0f, 1.1f, 0.9f, 2.0f, 2.0f, 2.0f)
            horizontalLineToRelative(5.0f)
            verticalLineToRelative(1.0f)
            curveToRelative(0.0f, 0.55f, 0.45f, 1.0f, 1.0f, 1.0f)
            horizontalLineToRelative(6.0f)
            curveToRelative(0.55f, 0.0f, 1.0f, -0.45f, 1.0f, -1.0f)
            verticalLineToRelative(-1.0f)
            horizontalLineToRelative(5.0f)
            curveToRelative(1.1f, 0.0f, 1.99f, -0.9f, 1.99f, -2.0f)
            lineTo(23.0f, 5.0f)
            curveToRelative(0.0f, -1.1f, -0.9f, -2.0f, -2.0f, -2.0f)
            close()
            moveTo(20.0f, 17.0f)
            lineTo(4.0f, 17.0f)
            curveToRelative(-0.55f, 0.0f, -1.0f, -0.45f, -1.0f, -1.0f)
            lineTo(3.0f, 6.0f)
            curveToRelative(0.0f, -0.55f, 0.45f, -1.0f, 1.0f, -1.0f)
            horizontalLineToRelative(16.0f)
            curveToRelative(0.55f, 0.0f, 1.0f, 0.45f, 1.0f, 1.0f)
            verticalLineToRelative(10.0f)
            curveToRelative(0.0f, 0.55f, -0.45f, 1.0f, -1.0f, 1.0f)
            close()
        }
    }
}

val Icons.Rounded.Widgets: ImageVector by lazy {
    materialIcon(name = "Rounded.Widgets") {
        materialPath {
            moveTo(13.0f, 14.0f)
            verticalLineToRelative(6.0f)
            curveToRelative(0.0f, 0.55f, 0.45f, 1.0f, 1.0f, 1.0f)
            horizontalLineToRelative(6.0f)
            curveToRelative(0.55f, 0.0f, 1.0f, -0.45f, 1.0f, -1.0f)
            verticalLineToRelative(-6.0f)
            curveToRelative(0.0f, -0.55f, -0.45f, -1.0f, -1.0f, -1.0f)
            horizontalLineToRelative(-6.0f)
            curveToRelative(-0.55f, 0.0f, -1.0f, 0.45f, -1.0f, 1.0f)
            close()
            moveTo(4.0f, 21.0f)
            horizontalLineToRelative(6.0f)
            curveToRelative(0.55f, 0.0f, 1.0f, -0.45f, 1.0f, -1.0f)
            verticalLineToRelative(-6.0f)
            curveToRelative(0.0f, -0.55f, -0.45f, -1.0f, -1.0f, -1.0f)
            lineTo(4.0f, 13.0f)
            curveToRelative(-0.55f, 0.0f, -1.0f, 0.45f, -1.0f, 1.0f)
            verticalLineToRelative(6.0f)
            curveToRelative(0.0f, 0.55f, 0.45f, 1.0f, 1.0f, 1.0f)
            close()
            moveTo(3.0f, 4.0f)
            verticalLineToRelative(6.0f)
            curveToRelative(0.0f, 0.55f, 0.45f, 1.0f, 1.0f, 1.0f)
            horizontalLineToRelative(6.0f)
            curveToRelative(0.55f, 0.0f, 1.0f, -0.45f, 1.0f, -1.0f)
            lineTo(11.0f, 4.0f)
            curveToRelative(0.0f, -0.55f, -0.45f, -1.0f, -1.0f, -1.0f)
            lineTo(4.0f, 3.0f)
            curveToRelative(-0.55f, 0.0f, -1.0f, 0.45f, -1.0f, 1.0f)
            close()
            moveTo(15.95f, 2.4f)
            lineTo(11.7f, 6.64f)
            curveToRelative(-0.39f, 0.39f, -0.39f, 1.02f, 0.0f, 1.41f)
            lineToRelative(4.25f, 4.25f)
            curveToRelative(0.39f, 0.39f, 1.02f, 0.39f, 1.41f, 0.0f)
            lineToRelative(4.25f, -4.25f)
            curveToRelative(0.39f, -0.39f, 0.39f, -1.02f, 0.0f, -1.41f)
            lineTo(17.37f, 2.4f)
            curveToRelative(-0.39f, -0.39f, -1.03f, -0.39f, -1.42f, 0.0f)
            close()
        }
    }
}

val Icons.Rounded.WifiOff: ImageVector by lazy {
    materialIcon(name = "Rounded.WifiOff") {
        materialPath {
            moveTo(20.06f, 10.14f)
            curveToRelative(0.56f, 0.46f, 1.38f, 0.42f, 1.89f, -0.09f)
            curveToRelative(0.59f, -0.59f, 0.55f, -1.57f, -0.1f, -2.1f)
            curveToRelative(-3.59f, -2.94f, -8.2f, -4.03f, -12.55f, -3.26f)
            lineToRelative(2.59f, 2.59f)
            curveToRelative(2.89f, -0.03f, 5.8f, 0.92f, 8.17f, 2.86f)
            close()
            moveTo(17.79f, 11.97f)
            curveToRelative(-0.78f, -0.57f, -1.63f, -1.0f, -2.52f, -1.3f)
            lineToRelative(2.95f, 2.95f)
            curveToRelative(0.24f, -0.58f, 0.1f, -1.27f, -0.43f, -1.65f)
            close()
            moveTo(13.95f, 16.23f)
            curveToRelative(-1.22f, -0.63f, -2.68f, -0.63f, -3.91f, 0.0f)
            curveToRelative(-0.59f, 0.31f, -0.7f, 1.12f, -0.23f, 1.59f)
            lineToRelative(1.47f, 1.47f)
            curveToRelative(0.39f, 0.39f, 1.02f, 0.39f, 1.41f, 0.0f)
            lineToRelative(1.47f, -1.47f)
            curveToRelative(0.49f, -0.47f, 0.39f, -1.28f, -0.21f, -1.59f)
            close()
            moveTo(19.68f, 17.9f)
            lineTo(4.12f, 2.34f)
            curveToRelative(-0.39f, -0.39f, -1.02f, -0.39f, -1.41f, 0.0f)
            curveToRelative(-0.39f, 0.39f, -0.39f, 1.02f, 0.0f, 1.41f)
            lineTo(5.05f, 6.1f)
            curveToRelative(-1.01f, 0.5f, -1.99f, 1.11f, -2.89f, 1.85f)
            curveToRelative(-0.65f, 0.53f, -0.69f, 1.51f, -0.1f, 2.1f)
            curveToRelative(0.51f, 0.51f, 1.32f, 0.56f, 1.87f, 0.1f)
            curveToRelative(1.0f, -0.82f, 2.1f, -1.46f, 3.25f, -1.93f)
            lineToRelative(2.23f, 2.23f)
            curveToRelative(-1.13f, 0.3f, -2.21f, 0.8f, -3.19f, 1.51f)
            curveToRelative(-0.69f, 0.5f, -0.73f, 1.51f, -0.13f, 2.11f)
            lineToRelative(0.01f, 0.01f)
            curveToRelative(0.49f, 0.49f, 1.26f, 0.54f, 1.83f, 0.13f)
            curveToRelative(1.19f, -0.84f, 2.58f, -1.26f, 3.97f, -1.29f)
            lineToRelative(6.37f, 6.37f)
            curveToRelative(0.39f, 0.39f, 1.02f, 0.39f, 1.41f, 0.0f)
            curveToRelative(0.39f, -0.37f, 0.39f, -1.0f, 0.0f, -1.39f)
            close()
        }
    }
}
