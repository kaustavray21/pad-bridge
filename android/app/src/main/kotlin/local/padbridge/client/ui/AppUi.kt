package local.padbridge.client.ui

import local.padbridge.client.FoundPc
import local.padbridge.client.PcAsk
import local.padbridge.client.mirror.MirrorQuality
import local.padbridge.client.protocol.HostAddress
import local.padbridge.client.protocol.PairingState
import local.padbridge.client.protocol.ConnectionState
import local.padbridge.client.protocol.DisplayInfo
import androidx.compose.ui.graphics.ImageBitmap
import local.padbridge.client.protocol.MirrorStatus
import local.padbridge.client.protocol.SecondScreenStatus
import local.padbridge.client.protocol.TabletAudioStatus
import local.padbridge.client.protocol.SoundOutput
import local.padbridge.client.protocol.VolumeState

/** What the user wants PadBridge to do (MODES_SECOND_SCREEN_PLAN.md §3). */
enum class Mode { EXTEND, MIRROR, SECOND_SCREEN }

/** Which page the app shows. */
enum class Screen { HOME, CONNECT, SETTINGS, EXTEND, MIRRORING, SECOND_SCREEN }

/** An app that can be opened on the second screen. */
data class LaunchableApp(val packageName: String, val label: String, val icon: ImageBitmap?)

/** A running mirror, for the "Now on …" page. */
data class MirrorRun(
    val display: String,
    val displayName: String,
    val quality: MirrorQuality,
    val framesSent: Long,
    val status: MirrorStatus?,
)

/** Everything the UI shows; rebuilt by the activity from the service's state. */
data class AppUi(
    val state: ConnectionState = ConnectionState.Connecting,
    val screen: Screen = Screen.HOME,
    val theme: ThemeChoice = ThemeChoice.SYSTEM,
    val mode: Mode = Mode.EXTEND,
    val display: String? = null,
    val quality: MirrorQuality = MirrorQuality.BALANCED,
    /** Second screen size: "compact", "comfortable", or "large". */
    val tvSize: String = "compact",
    /** Packages recently opened on the second screen, newest first. */
    val tvRecents: List<String> = emptyList(),
    val mirror: MirrorRun? = null,
    /** The PC picture is on screen (Extend mode, first frame decoded). */
    val pcVisible: Boolean = false,
    /** Keep the stats line on screen instead of hiding it after connecting. */
    val keepStats: Boolean = false,
    /** PCs found on this network, for the Connect page. */
    val foundPcs: List<FoundPc> = emptyList(),
    val pairing: PairingState? = null,
    /** A PC asking to pair with this device. */
    val pairAsk: PcAsk? = null,
    /** Apps for "Open an app on the TV" (loaded when the second screen is chosen). */
    val apps: List<LaunchableApp> = emptyList(),
) {
    val secondScreen: SecondScreenStatus? get() = connected?.secondScreen
    val tabletAudio: TabletAudioStatus get() = connected?.tabletAudio ?: TabletAudioStatus()
    val connected: ConnectionState.Connected? get() = state as? ConnectionState.Connected
    val displays: List<DisplayInfo> get() = connected?.displays.orEmpty()
    val soundOutputs: List<SoundOutput> get() = connected?.soundOutputs.orEmpty()
    val volume: VolumeState? get() = connected?.volume
    fun can(capability: String) = connected?.session?.capabilities?.contains(capability) == true

    /** The display a mirror would go to: the choice if still there, else the PC's default. */
    val chosenDisplay: DisplayInfo?
        get() = displays.firstOrNull { it.id == display } ?: displays.firstOrNull { it.isDefault } ?: displays.firstOrNull()
}

interface UiActions {
    fun selectMode(mode: Mode)
    fun selectDisplay(id: String)
    fun selectQuality(quality: MirrorQuality)
    fun start()
    fun stopMirror()
    fun switchMirror(id: String)
    fun chooseSound(id: String)
    fun setVolume(level: Double)
    fun toggleMute()
    fun setKeepStats(keep: Boolean)
    fun openOnPc(url: String)
    fun chooseTabletSound(id: String)
    fun openOnTv(packageName: String)
    fun stopSecondScreen()
    fun switchSecondScreen(id: String)
    fun selectTvSize(size: String)
    fun secondScreenKey(key: String)
    fun goHome()
    fun openSettings()
    fun selectTheme(theme: ThemeChoice)
    fun openConnect()
    fun closeConnect()
    fun pairWith(address: HostAddress)
    fun answerCode(same: Boolean)
    fun answerAsk(pair: Boolean)
    fun backToApps()
    fun disconnect()
}
