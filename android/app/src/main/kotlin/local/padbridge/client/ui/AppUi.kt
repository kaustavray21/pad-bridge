package local.padbridge.client.ui

import local.padbridge.client.Voice
import androidx.compose.ui.graphics.ImageBitmap
import local.padbridge.client.PcAsk
import local.padbridge.client.SearchState
import local.padbridge.client.mirror.MirrorQuality
import local.padbridge.client.protocol.Box
import local.padbridge.client.protocol.ConnectionState
import local.padbridge.client.protocol.DisplayInfo
import local.padbridge.client.protocol.HostAddress
import local.padbridge.client.protocol.MirrorStatus
import local.padbridge.client.protocol.PairingState
import local.padbridge.client.protocol.SecondScreenStatus
import local.padbridge.client.protocol.SoundOutput
import local.padbridge.client.protocol.TabletAudioStatus
import local.padbridge.client.protocol.TextFocus
import local.padbridge.client.protocol.VolumeState

/** What the user wants PadBridge to do (MODES_SECOND_SCREEN_PLAN.md §3). */
enum class Mode { EXTEND, MIRROR, SECOND_SCREEN }

/** Which page the app shows. */
enum class Screen { HOME, DEVICES, SETTINGS, EXTEND, MIRRORING, SECOND_SCREEN }

/**
 * The page to show after something changed. A running mirror or second screen has a page of its
 * own, but never pulls the user away from Devices or Settings; Home leads back to it.
 */
fun pageFor(current: Screen, mirroring: Boolean, secondScreen: Boolean): Screen = when {
    current == Screen.DEVICES || current == Screen.SETTINGS -> current
    mirroring -> Screen.MIRRORING
    secondScreen -> Screen.SECOND_SCREEN
    current == Screen.MIRRORING || current == Screen.SECOND_SCREEN -> Screen.HOME
    else -> current
}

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
    /** Offer the small keyboard when a text box on the PC picture is tapped. */
    val keyboard: Boolean = true,
    val keyboardScale: Float = 1f,
    /** Set while the small keyboard listens. */
    val voice: Voice? = null,
    val camera: CameraUse = CameraUse.OFF,
    /** Where the PC picture is in the window, and where it was last touched, in pixels. */
    val picture: Box? = null,
    val tapX: Int = 0,
    /** Paired and nearby PCs, for the Devices page. */
    val pcs: List<PcEntry> = emptyList(),
    /** On a local network, so that PCs can be found. */
    val wifi: Boolean = true,
    val search: SearchState = SearchState.IDLE,
    /** Android's Wireless debugging is off; the second screen needs it on Wi-Fi. */
    val wirelessDebuggingOff: Boolean = false,
    /** What PCs call this device. */
    val deviceName: String = "",
    val pairing: PairingState? = null,
    /** The selected PC while it has not answered yet. */
    val waitingFor: String? = null,
    /** A PC asking to pair with this device, or to be used instead of [chosenPc]. */
    val ask: PcAsk? = null,
    val chosenPc: String? = null,
    /** Apps for "Open an app on the TV" (loaded when the second screen is chosen). */
    val apps: List<LaunchableApp> = emptyList(),
) {
    val secondScreen: SecondScreenStatus? get() = connected?.secondScreen
    val tabletAudio: TabletAudioStatus get() = connected?.tabletAudio ?: TabletAudioStatus()
    val connected: ConnectionState.Connected? get() = state as? ConnectionState.Connected
    val displays: List<DisplayInfo> get() = connected?.displays.orEmpty()
    val soundOutputs: List<SoundOutput> get() = connected?.soundOutputs.orEmpty()
    val textFocus: TextFocus? get() = connected?.textFocus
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
    fun setKeyboard(on: Boolean)
    fun setKeyboardScale(scale: Float)
    fun typeText(text: String)
    fun typeKey(keysym: Int)
    /** Starts voice typing, or ends the phrase. */
    fun toggleVoice()
    fun cancelVoice()
    fun useCamera(use: CameraUse)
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
    fun openDevices()
    fun openWirelessDebugging()
    fun searchPcs()
    fun closePairing()
    fun connectTo(keyId: String)
    fun forgetPc(keyId: String)
    fun renameDevice(name: String)
    fun pairWith(address: HostAddress)
    fun answerCode(same: Boolean)
    fun answerAsk(yes: Boolean)
    fun backToApps()
    fun disconnect()
}

/** Which of this device's cameras the PC gets. */
enum class CameraUse(val label: String) { OFF("Off"), AUTO("Automatic"), FRONT("Front"), BACK("Back") }
