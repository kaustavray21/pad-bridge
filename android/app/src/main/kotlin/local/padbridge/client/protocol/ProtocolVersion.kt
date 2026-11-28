package local.padbridge.client.protocol

/** Protocol constants shared with the host; see protocol/PROTOCOL.md. */
object ProtocolVersion {
    const val MAJOR = 1
    const val MINOR = 5
    const val STRING = "$MAJOR.$MINOR"

    /** Default `adb reverse` port (PROTOCOL.md §1). */
    const val DEFAULT_PORT = 27200
}
