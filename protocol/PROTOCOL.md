# PadBridge protocol v1

Status: **draft 1.9**. This document is the contract between the Ubuntu host and the Android client. Host and client code must follow it; any change to it is a separate `docs(protocol)` or `feat(protocol)` commit.

Machine-readable message definitions live in [`schemas/v1/messages.schema.json`](schemas/v1/messages.schema.json). Examples live in [`examples/v1/`](examples/v1/) and are validated by `make test`. Byte-level framing and handshake-proof vectors shared by the host and Android tests live in [`test-vectors/v1/`](test-vectors/v1/).

The key words MUST, SHOULD, and MAY are used as in RFC 2119.

## 1. Transport

```text
Android client ──TCP──▶ tablet 127.0.0.1:PORT ──adb reverse──▶ host 127.0.0.1:PORT
```

- **USB:** one TCP connection created with `adb reverse tcp:PORT tcp:PORT`. The default port is **27200** (chosen to avoid scrcpy's 27183). This listener is plain TCP and MUST be bound to `127.0.0.1` only.
- **Local network (1.7):** the same protocol inside TLS on a second listener (§1.1). The host MUST NOT accept plain TCP on any non-loopback interface.
- The host accepts **one** authenticated client at a time. A connection authenticated with a *different* `key_id` receives `error{code:"busy"}` and is closed. A new connection with the *same* `key_id` replaces the old one (which receives `bye{reason:"restart"}`), so a tablet recovers immediately after a cable replug instead of waiting for the old session's heartbeat timeout.
- All multi-byte integers are **big-endian**.

### 1.1 Local network (protocol 1.7)

```text
Android client ──TLS 1.2+──▶ host LAN address:27201
```

- Off until the user turns wireless on. The host listens only on physical network interfaces, never on VPN, container, or other virtual ones, unless one is named in its configuration.
- The host has one long-lived self-signed certificate. Its identity is the **fingerprint**: SHA-256 of the DER-encoded certificate. The client learns it while pairing (§5.1) and MUST refuse any other certificate. Names, issuers, and expiry dates in the certificate carry no meaning.
- Nothing inside changes: framing, `challenge`, `hello`, and both proofs are the same as over USB.
- The host announces itself with DNS-SD as `_padbridge._tcp`. TXT records: `v` is the protocol version and `id` is the first 16 hex digits of the fingerprint. They are hints for finding the host; only the pinned certificate proves who it is.
- The limit on failed attempts (§5.1) applies per client address, so one device cannot lock out another.

### 1.2 Finding clients (protocol 1.8)

- While the app runs it announces itself with DNS-SD as `_padbridge-app._tcp`, so that the host can list it. The service name is the device's name. TXT records: `v` is the protocol version and `id` is `hello.device.id` (§5).
- The port in the announcement means nothing: the app listens on none, and the client always makes the connection.
- The announcement carries no key, certificate, serial number, or model. Anyone on the network can read or fake it, so the host uses it only to list devices, never to trust one.
- The host can ask one device to act. While it does, it announces a service `_padbridge-ask._tcp` under a new random name, at the address and port of its TLS listener. TXT records: `for` is the device's ID, `do` is `pair` or `connect`, `id` is the host's ID (§1.1), and `name` is the host's name. Other devices MUST ignore it.
- `do=pair`: the app, only while it is on screen, asks its user whether to pair, then starts §5.5. The host meanwhile accepts pairing from that device only. `do=connect`: a request to be chosen. The app belongs to one **selected** host, which only its user changes. If the request comes from the selected host, the app connects. If it comes from another paired host, the app, only while it is on screen, asks its user whether to use that host instead, and changes nothing without a yes. Requests from hosts it is not paired with are ignored. A faked request can therefore show a question or cause a connection to the selected host, which still has to prove itself, nothing more.
- The app MUST NOT try any host but the selected one, not even over a cable or while the selected one is away. The host SHOULD let a `connect` request stand for 30 s, because a person may have to answer it.

## 2. Framing

Each message is one frame: a 12-byte header followed by `length` payload bytes.

| Offset | Size | Field | Value |
|---:|---:|---|---|
| 0 | 2 | `magic` | ASCII `PB` (`0x50 0x42`) |
| 2 | 1 | `version_major` | `1` |
| 3 | 1 | `channel` | `0` control, `1` input, `2` video, `3` audio, `4` mirror |
| 4 | 1 | `flags` | channel-specific; must be `0` where none are defined |
| 5 | 3 | `reserved` | `0`; receivers ignore |
| 8 | 4 | `length` | payload length in bytes |

Maximum payload length per channel:

| Channel | Payload | Max `length` |
|---|---|---:|
| 0 control | UTF-8 JSON object | 65 536 |
| 1 input | UTF-8 JSON object | 16 384 |
| 2 video | binary chunk (§7) | 65 536 |
| 3 audio | PCM (§7.3), protocol 1.1 | 16 384 |
| 4 mirror | binary chunk (§7.5), protocol 1.3 | 65 536 |
| 5 camera | binary chunk (§7.10), protocol 1.10 | 65 536 |

A wrong `magic`, an unknown `version_major` or `channel`, or a `length` above the limit is a fatal protocol error (§10).

### 2.1 Scheduling

Logical channels share one socket, so the sender MUST schedule whole frames in priority order **input > control > video**. Video access units are split into chunks of at most 64 KiB, so an input frame never waits behind more than one video chunk. Senders MUST NOT block input on a full video queue; the video queue is bounded and drops non-key frames first (§7.2).

## 3. JSON messages

Control and input payloads are JSON objects with a `type` string. Each type belongs to exactly one channel; a type sent on the wrong channel is `invalid_message`.

| Type | Channel | Direction | Purpose |
|---|---|---|---|
| `challenge` | control | host → client | Authentication nonce; first frame on every connection |
| `hello` | control | client → host | Version, device, capabilities, authentication proof |
| `welcome` | control | host → client | Accepted version, session, capabilities, host proof |
| `geometry` | control | client → host | Surface, content rectangle, rotation, insets |
| `geometry_ack` | control | host → client | Monitor size and scale applied to a geometry epoch |
| `stream_config` | control | host → client | Codec and resolution for a video epoch |
| `keyframe_request` | control | client → host | Ask for a new keyframe |
| `mode` | control | client → host | Active input mode (informational) |
| `status` | control | host → client | Health of each host component |
| `ping` / `pong` | control | both | Liveness and clock-offset estimation |
| `error` | control | both | Error report (§10) |
| `bye` | control | both | Orderly shutdown |
| `volume` | control | client → host | 1.2: set the PC's output volume or mute (§7.4) |
| `volume_state` | control | host → client | 1.2: the PC's output volume in effect (§7.4) |
| `displays` | control | host → client | 1.3: physical outputs that can show the mirror (§7.5) |
| `mirror_start` | control | client → host | 1.3: start or restart sending the client's screen (§7.5) |
| `mirror_stop` | control | both | 1.3: end the mirror (§7.5) |
| `mirror_state` | control | host → client | 1.3: state of the host's mirror viewer (§7.5) |
| `mirror_keyframe_request` | control | host → client | 1.3: ask the client for a mirror keyframe (§7.5) |
| `camera_start` | control | client → host | 1.10: start or restart sending the client's camera (§7.10) |
| `camera_stop` | control | client → host | 1.10: the camera is off (§7.10) |
| `camera_state` | control | host → client | 1.10: state of the host's virtual camera (§7.10) |
| `camera_keyframe_request` | control | host → client | 1.10: ask the client for a camera keyframe (§7.10) |
| `camera_wanted` | control | host → client | 1.10: whether an app on the host wants the client's camera now (§7.10) |
| `audio_outputs` | control | host → client | 1.4: the PC's sound outputs (§7.6) |
| `audio_output` | control | client → host | 1.4: choose the PC's sound output (§7.6) |
| `open_url` | control | client → host | 1.4: open an https link in the PC's browser (§7.7) |
| `second_screen_start` | control | client → host | 1.5: give a PC display its own Android desktop (§7.8) |
| `second_screen_state` | control | host → client | 1.5: state of the second screen (§7.8) |
| `second_screen_stop` | control | both | 1.5: end the second screen (§7.8) |
| `second_screen_app` | control | client → host | 1.5: open an app on the second screen (§7.8) |
| `second_screen_key` | control | client → host | 1.6: back, home, recent apps, forward on the second screen (§7.8) |
| `tablet_audio` | control | client → host | 1.5: where the tablet's sound plays (§7.9) |
| `tablet_audio_state` | control | host → client | 1.5: where the tablet's sound plays now (§7.9) |
| `text_focus` | control | host → client | 1.9: a text box on the client's monitor has the cursor (§8.1) |
| `pair_request` | control | client → host | 1.7: ask to pair; replaces `hello` (§5.5) |
| `pair_nonce` | control | host → client | 1.7: the host's random value (§5.5) |
| `pair_reveal` | control | client → host | 1.7: the client's random value (§5.5) |
| `pair_confirm` | control | client → host | 1.7: whether the user accepted the code (§5.5) |
| `pair_result` | control | host → client | 1.7: the new key (§5.5) |
| `touch` | input | client → host | Direct-touch contacts |
| `pointer` | input | client → host | Mouse-style motion, buttons, scroll |
| `key` | input | client → host | Key press or release (X keysym) |
| `text` | input | client → host | Committed IME text |
| `input_ack` | input | host → client | Input acceptance and latency |

## 4. Versioning and compatibility

- `version_major` in the frame header and `protocol.major` in `hello` MUST match. If not, the host sends `error{code:"version_unsupported"}` with its supported major and closes.
- Minor versions are backward compatible. The session uses `min(client.minor, host.minor)`, returned in `welcome`.
- Receivers MUST ignore unknown JSON fields.
- An unknown `type` on a known channel gets a non-fatal `error{code:"unknown_type"}` and is otherwise ignored.
- A minor version may add optional fields, new message types, new capabilities, new error codes, and new channels that are only used after a capability is granted (1.1 adds channel 3, 1.3 adds channel 4, 1.7 adds pairing messages that are only used after TLS, 1.8 adds fields that name both ends, 1.9 adds `text_focus`). Anything else (removing or renaming fields, changing units or framing) requires a new major version.
- Features are enabled only through capabilities (§5.3), never by checking version numbers.

## 5. Session lifecycle

```text
connect ─▶ challenge ─▶ hello ─▶ welcome ─▶ geometry ─▶ geometry_ack ─▶ stream_config ─▶ video/input
                                                  ▲                                   │
                                                  └──────── geometry (rotation) ──────┘
```

1. On accept, the host sends `challenge`. Since 1.8 it carries `host_id`, the same 16 hex digits as in the announcement (§1.1), and `host_name`. A client paired with several PCs uses `host_id` to pick the key. Both are unproven until `welcome`: a wrong `host_id` only makes authentication fail.
2. The client MUST send `hello` within 5 s or the host closes the connection. Since 1.8 `device` (here and in `pair_request`) carries `name`, the user's name for the device, and `id`, 16 random hex digits that the app makes once. The host uses `id` only to recognise the device in its announcements, never to authenticate it.
3. The host verifies the proof and replies with `welcome`, or with `error{code:"auth_failed"}` and closes.
4. The client sends `geometry`. The host replies with `geometry_ack`, then `stream_config`, then a keyframe.
5. Input is accepted only after `geometry_ack`. Earlier input is dropped and acknowledged with status `not_ready`.
6. Either side may send `bye` and then close. After `bye{reason:"user"}` from the host, the client MUST NOT reconnect until its user or a `connect` request (§1.2) says so.

### 5.1 Pairing and authentication

Every tablet is paired once. The host creates a random 256-bit key and a `key_id`, then delivers both to the client by one of these routes:

- **ADB:** an explicit intent to a receiver in the app that is protected by a permission only the ADB shell holds (for example `android.permission.DUMP`). It also carries the certificate fingerprint, so a tablet paired over USB can connect wirelessly.
- **Matching code (1.7):** over TLS, confirmed by the user on both screens (§5.5).

The key is sent over the protocol only in `pair_result`, inside TLS. All proofs are `base64(HMAC-SHA256(key, label ‖ host_nonce ‖ client_nonce))`, where the nonces are the raw 32-byte values and the labels are:

| Proof | `label` |
|---|---|
| `hello.auth.proof` | ASCII `padbridge/1 hello` |
| `welcome.auth.proof` | ASCII `padbridge/1 welcome` |

The host compares proofs in constant time. After 5 failed attempts in 60 s it MUST refuse new connections for 60 s.

**Why authentication is required over USB:** `adb reverse` lets *any* app on the tablet reach the host port. Without a proof, any installed app could inject keystrokes into the Ubuntu session.

### 5.2 Liveness

- Each side sends `ping` every `heartbeat_ms` (from `welcome`, default 1000).
- Silence on the socket for `5 × heartbeat_ms` means the transport is dead.
- `pong` echoes the `ping` timestamp, which lets the host estimate the client clock offset for latency statistics.

### 5.3 Capabilities

`hello.capabilities` lists what the client supports. `welcome.capabilities` is the subset the host also supports and has enabled for this session.

| Capability | Meaning |
|---|---|
| `video.h264` | H.264 Annex-B video (required in v1) |
| `input.touch` | `touch` messages |
| `input.pointer` | `pointer` messages |
| `input.keyboard` | `key` messages |
| `input.text` | `text` messages |
| `audio.output` | 1.1: the host sends PC audio on channel 3 (§7.3) |
| `control.volume` | 1.2: the client controls the PC's output volume (§7.4) |
| `video.mirror` | 1.3: the client sends its own screen on channel 4 and the host shows it (§7.5) |
| `video.camera` | 1.10: the client sends its camera on channel 5 and the host offers it as a camera (§7.10) |
| `audio.outputs` | 1.4: the client chooses the PC's sound output (§7.6) |
| `control.open_url` | 1.4: the client opens https links in the PC's browser (§7.7) |
| `display.second_screen` | 1.5: the host can give a PC display its own Android desktop from the client (§7.8) |
| `audio.tablet_capture` | 1.5: the host can play the client's sound on a PC output (§7.9) |
| `input.text_focus` | 1.9: the host tells which text box has the cursor (§8.1) |
| `input.stylus` | Reserved: pressure and tilt on `touch` contacts |
| `clipboard.text` | Reserved for a later minor version |
| `control.calibration` | `geometry.calibration` is honoured |

Sending a message whose capability was not granted produces `error{code:"capability_missing"}`.

### 5.4 Reconnect

When a connection ends for any reason, the host MUST:

- cancel every active touch contact;
- release every pressed key and pointer button;
- discard queued input and video.

A new connection starts again from step 1. A capture or encoder restart MUST NOT close the connection. It is reported through `status` and recovered with a new `stream_config` and keyframe.

### 5.5 Pairing with a matching code (protocol 1.7)

Only over TLS, and only while the user has opened pairing on the host (for 2 minutes). After `challenge`, the client sends `pair_request` instead of `hello`:

```text
client                                       host
  pair_request{commitment}          ─▶
                                    ◀─  pair_nonce{host_nonce}
  pair_reveal{client_nonce}         ─▶  checks the commitment
        both show the same 6-digit code; the user compares them
  pair_confirm{accepted}            ─▶  and the user accepts on the host
                                    ◀─  pair_result{key_id, key}
```

- `F` is the certificate fingerprint: the host's own, and on the client that of the certificate it received in this TLS connection.
- `commitment = SHA256("padbridge/1 pair-commit" ‖ F ‖ client_nonce)`.
- `code` = the first 8 bytes of `SHA256("padbridge/1 pair-code" ‖ F ‖ host_nonce ‖ client_nonce)` as a big-endian integer, modulo 1 000 000, shown with leading zeros.
- Nonces are 32 random bytes, new for every attempt. The client commits before it sees `host_nonce`, so a device in the middle has a one-in-a-million chance per attempt.
- The host sends `pair_result` only after **both** users' confirmations. The client stores the key and `F` together, then closes and connects normally.
- `replaces` in `pair_request` names a key the client already holds for this host. The host revokes it when the new key is issued.
- One attempt at a time. The host closes pairing after a success or 3 failed attempts. Outside pairing, over plain TCP, or during another attempt the answer is `error{code:"pairing_closed"}`; a wrong commitment, a refusal, or a timeout is `error{code:"pairing_failed"}`.

## 6. Geometry and coordinates

### 6.1 Coordinate spaces

| Space | Units | Origin | Owner |
|---|---|---|---|
| **S**: surface | Android view pixels | Top-left of the video `SurfaceView`, current device orientation | Client |
| **C**: content rectangle | Pixels in S | Where the decoded frame is drawn after letterboxing | Client |
| **N**: normalized video | `0.0`–`1.0` floats | Top-left of the frame **as encoded** | Wire format |
| **M**: monitor | Mutter logical pixels | Top-left of the virtual monitor | Host |

### 6.2 Rules

- All input coordinates on the wire are in **N**.
- The client converts S → N by subtracting `content_rect.x/y`, dividing by `content_rect.w/h`, and undoing `video_rotation`.
- Points outside the content rectangle are clamped to `[0,1]`. The client SHOULD NOT start a contact (`down`) outside it.
- The host converts N → M as `M = calibration · N`, then multiplies by `monitor.logical_width/height`. The `calibration` matrix (row-major 2×3, default identity) applies only when `control.calibration` was granted.
- `geometry.epoch` is a `uint32` that the client increments on every change: rotation, resize, inset change, or new calibration.
- Each input message carries the epoch it was computed with. The host keeps the latest two epochs. Input that references an older epoch is dropped and acknowledged with status `stale_geometry`.
- Normalized values SHOULD carry at least 5 decimal places. That is under 0.03 px of error on a 2408 px edge.

### 6.3 Time

Timestamps (`t_us`) are microseconds on the sender's **monotonic** clock (`SystemClock.uptimeNanos()/1000` on Android, `CLOCK_MONOTONIC` on the host). They are only meaningful as differences, or after offset correction via `ping`/`pong`.

## 7. Video channel

### 7.1 Chunks

An H.264 access unit (Annex-B, including SPS/PPS on keyframes) is sent as one or more video frames. Header `flags`: bit 0 = `FIRST`, bit 1 = `LAST`. A single-chunk access unit has both bits set.

A chunk with `FIRST` set begins with a 20-byte sub-header, followed by bitstream bytes:

| Offset | Size | Field |
|---:|---:|---|
| 0 | 4 | `stream_epoch`: matches `stream_config.stream_epoch` |
| 4 | 8 | `pts_us`: host monotonic capture time |
| 12 | 1 | `frame_flags`: bit 0 keyframe, bit 1 codec config only |
| 13 | 3 | reserved, `0` |
| 16 | 4 | `au_size`: total bitstream bytes in this access unit |

Later chunks contain bitstream bytes only. The receiver MUST discard a partial access unit if the next video frame has `FIRST` set before `LAST` arrived, or if the bytes received exceed `au_size`.

### 7.2 Flow and recovery

- The host keeps at most **15** live access units in its video queue (a new subscriber first receives the cached GOP, which may be longer). When full, it drops the whole backlog, forces a keyframe, and sends nothing until that keyframe arrives.
- Over TLS (§1.1) the host lowers the encoder's bitrate while frames keep waiting in that queue, and raises it slowly back to the configured value. The stream epoch does not change; clients need not do anything.
- Each `stream_config` starts a new `stream_epoch`. The client discards frames from other epochs, and frames of the current epoch until a keyframe arrives.
- The client sends `keyframe_request` after a decoder error or a discarded frame. The host accepts one request per 250 ms and forces at most one encoder keyframe per second; a request inside that second is honoured at the first new frame after it.

### 7.3 Audio (protocol 1.1)

- Sent only to a client granted `audio.output`, so a 1.0 client never sees channel 3.
- Payload: interleaved signed 16-bit little-endian PCM, 48 000 Hz, 2 channels (left, right),
  a whole number of 4-byte sample frames; no header, flags `0`. The host sends chunks of
  about 21 ms.
- Audio is real-time: the host keeps at most 200 ms queued and drops the oldest chunks
  beyond that. It stops sending during sustained silence (after 500 ms of zeros), so a gap
  means silence, not loss.
- The client plays chunks in order with a small jitter buffer and MAY drop the oldest audio
  to keep its latency bounded.

### 7.4 PC volume (protocol 1.2)

Only with `control.volume` granted; the host grants it only when it can control its volume.

- The volume is that of the PC's **default output device**, whichever it is (built-in
  speakers, Bluetooth, or the tablet speakers of §7.3).
- `volume` (client → host) carries `level` (`0.0`–`1.0`, where `1.0` is 100 %), `muted`
  (boolean), or both. Levels are absolute, so a sender MAY coalesce them and send only the
  latest. The host clamps `level` to `[0,1]`.
- `volume_state` (host → client) carries `level`, `muted`, and optionally `device`, a
  human-readable name of the output. The host sends it after `welcome`, after each
  `volume`, and whenever the volume changes on the PC (checked about twice a second).

### 7.5 Mirror: the client's screen on a host display (protocol 1.3)

Only with `video.mirror` granted. The picture flows the other way: the client captures its
own screen and the host shows it fullscreen on one of its physical displays.

- After `welcome`, and whenever its monitors change, the host sends `displays`: every
  physical output it can show the mirror on (never PadBridge's own virtual monitor). `id`
  is the connector name (for example `HDMI-1`); at most one entry has `default: true`.
- The client sends `mirror_start` with the target `display`, the `codec` (`h264`), the
  encoded `width` and `height`, `fps`, and a new `stream_epoch`. A rotation or a resize is a
  new `mirror_start` with a higher epoch; the host keeps its window and restarts decoding.
- The host answers with `mirror_state`: `starting`, then `showing` once the first frame is
  decoded. On `failed` (`detail` says why, for example `display disconnected`) or `stopped`,
  the client stops capturing. Either side may send `mirror_stop`.
- Channel 4 frames use exactly the chunk format of §7.1 (`FIRST`/`LAST` flags, 20-byte
  sub-header), carry the epoch of the latest `mirror_start`, and are sent only between
  `mirror_start` and the end of the mirror. Frames of an older epoch are discarded.
- The client schedules input > control > mirror. It keeps at most 15 access units queued;
  beyond that it drops the backlog and sends from the next keyframe. The host sends
  `mirror_keyframe_request` when its decoder (re)starts or loses frames.
- While a mirror runs the host MAY pause the video channel and remove the virtual monitor;
  it resumes with `stream_config` and a keyframe after the mirror ends.

### 7.6 PC sound outputs (protocol 1.4)

Only with `audio.outputs` granted.

- The host sends `audio_outputs` after `welcome` and whenever the list or the default
  changes. Each output has a stable `id`, a human `name`, and a `kind`: `hdmi` (a display's
  speakers), `bluetooth`, `builtin` (the computer's own), `tablet` (the client's speakers,
  §7.3), or `other`. At most one is `default`. Outputs with nothing plugged in are left out.
- The client sends `audio_output` with an `id` to make that output the PC's default. The
  host answers with a new `audio_outputs`. An unknown `id` gets `invalid_message`.

### 7.7 Open a link on the PC (protocol 1.4)

Only with `control.open_url` granted. `open_url` carries an `https://` URL of at most
2048 characters; the host opens it in the user's default browser. Any other scheme is
`invalid_message`. This lets the client hand over things it cannot show itself, such as a
streaming service whose app blocks screen capture.

### 7.8 Second screen (protocol 1.5)

Only with `display.second_screen` granted. The host creates a second Android display on
the client over adb (scrcpy's server, run as the shell user; see
`investigations/exp-006.md`), shows it fullscreen on a PC display, and forwards the PC's
mouse and keyboard to it. None of this travels on the PadBridge connection. In a session over
the local network the host uses Android's Wireless debugging, only at the address of that
session, and closes that adb connection when the session ends; the same goes for §7.9.

- `second_screen_start` names the PC `display` (an `id` from `displays`, §7.5) and a
  `quality` (`balanced`: 1080p30, `smooth`: 1080p60, `sharp`: the display's size at 30 fps).
- The host answers with `second_screen_state`: `starting`, `showing`, then `failed` or
  `stopped` with a `detail`. Either side may send `second_screen_stop`; the apps on the
  second display close.
- `second_screen_app` opens an installed app (by `package`) on the second display.
- 1.6: `second_screen_start` MAY carry `size` (`compact`, `comfortable`, `large`: about
  160, 200, 240 dpi on a 1080p display; default `compact`). `second_screen_state` carries
  `android_display`, the second display's Android id, once known, so the client can open
  apps there itself. The host opens the client's own launcher (`TvLauncherActivity`) on the
  second display. `second_screen_key` sends `back`, `home` (that launcher), `recents` (its
  recent apps), or `forward`.
- A mirror (§7.5) and a second screen never run at once; starting one ends the other.

### 7.9 Tablet sound (protocol 1.5)

Only with `audio.tablet_capture` granted. `tablet_audio` names where the client's own sound
plays: `tablet` (the client's speakers, or its Bluetooth device) or the `id` of a PC output
(§7.6). For a PC output the host captures the client's sound over adb, which silences the
client, and plays it on that output. The host answers with `tablet_audio_state`: `tablet`,
`starting`, `playing`, or `failed` with a `detail`. Apps that block capture keep playing on
the client.

### 7.10 Camera: the client's camera as a camera of the host (protocol 1.10)

Only with `video.camera` granted. It works like the mirror (§7.5) and may run next to the
video, the mirror and the second screen.

- The client sends `camera_start` with the `codec` (`h264`), `width`, `height`, `fps`, and a new
  `stream_epoch`. `rotation` (0, 90, 180 or 270, default 0) is how far the host turns the
  picture clockwise to make it upright. Another camera or a rotation is a new `camera_start` with a higher epoch.
- The host answers with `camera_state`: `starting`, then `showing` once its virtual camera gets
  pictures. On `failed` (`detail` says why) or `stopped` the client turns its camera off.
- Channel 5 frames use the chunk format of §7.1 and the queue rules of §7.5; the host sends
  `camera_keyframe_request` when its decoder (re)starts or loses frames.
- The client sends `camera_stop` when the user turns the camera off. The end of the connection
  also ends it.
- `camera_stop` and `camera_state` carry the `stream_epoch` they are about. Each side ignores one
  about an earlier camera: the answer to the last `camera_stop` may come after the next `camera_start`.
- `camera_wanted` tells whether an app on the host is looking at the client's camera right now.
  The client may turn its camera on and off with it, but only if its user chose that.

## 8. Input channel

- `seq` is a `uint32` per connection, incremented by 1 on every input message across all input types, starting at 1.
- **`touch`:** one message per Android `MotionEvent`. `contacts` holds every contact that changed. `action` is `down`, `move`, `up` or `cancel`. `id` is the stable Android pointer ID for the life of a contact. The client MAY coalesce consecutive `move` messages for the same contacts, but MUST NOT drop or reorder `down`, `up` or `cancel`.
- **`pointer`:**
  - `motion`: carries `x`,`y` in N for absolute moves, or `dx`,`dy` in M pixels for relative moves.
  - `button`: carries `button` (`left`, `middle` or `right`) and `pressed`.
  - `scroll`: carries `dx`,`dy` in scroll steps; fractional values are allowed.
- **`key`:** carries `keysym` (X11 keysym, as used by Mutter `NotifyKeyboardKeysym`) and `pressed`. The host tracks pressed keys for release on disconnect.
- **`text`:** carries committed IME text. The host types it as keysyms and MUST NOT interpret it as commands.
- **`input_ack`:** the host sends one at least every 50 ms while input is flowing. It contains:
  - `up_to_seq`: highest `seq` processed;
  - `status`: `accepted`, `delayed`, `not_ready`, `stale_geometry` or `unavailable`;
  - `host_latency_us`: receive-to-inject time;
  - `dropped`: messages dropped since the last ack.

  The client shows the status, so the user can see when touch is delayed or unavailable.

### 8.1 Text boxes (protocol 1.9)

Only with `input.text_focus` granted. After a tap on the client's monitor that puts the cursor into a text box, the host sends `text_focus` with `active: true`, `tapped: true`, and the `rect` of the box or of the cursor in it, in N (§6). The client can then offer a keyboard there and sends what is typed as `text` and `key`. The host sends it again without `tapped` when the cursor moves, and with `active: false` when no text box on this monitor has the cursor any more. A tap that does not lead to a text box sends nothing. Where the host cannot tell, it sends nothing either.

Characters that the PC's keyboard layout does not have may be ignored (GNOME). The host never logs what is typed.

## 9. Host status

`status` reports each host component separately, so that an encoder failure is never shown as a tablet disconnect.

- Components: `display`, `capture`, `encoder` and `input`.
- Each component has a `state`: `starting`, `ok`, `degraded`, `restarting`, `failed` or `unavailable`.
- Each component MAY include a human-readable `detail`. `encoder.name` names the active encoder (for example `vah264enc` or `x264enc`).
- The host sends `status` after `welcome` and on every state change.

## 10. Errors

`error` carries `code`, `fatal`, an optional `message` for humans, and an optional `ref_seq`. After sending a fatal error, the sender closes the connection.

| Code | Fatal | Meaning |
|---|:---:|---|
| `version_unsupported` | yes | Major version mismatch; `message` names the supported major |
| `auth_failed` | yes | Missing or wrong `hello.auth.proof`, or unknown `key_id` |
| `busy` | yes | Another client is connected |
| `malformed_frame` | yes | Bad magic, unknown channel, or truncated header |
| `frame_too_large` | yes | `length` above the channel limit |
| `pairing_closed` | yes | 1.7: pairing is not open, or another device is pairing |
| `pairing_failed` | yes | 1.7: the pairing attempt was refused, timed out, or was altered |
| `invalid_message` | no | JSON did not parse or failed the schema; wrong channel for its type |
| `unknown_type` | no | Unknown `type` on a known channel |
| `capability_missing` | no | Message requires a capability that was not granted |
| `not_ready` | no | Message arrived before the session state allows it |
| `internal` | no | Host-side failure; see `status` for component state |

## 11. Out of scope for v1

- Clipboard.
- Stylus pressure and tilt.
- Multiple simultaneous clients.
- The TV browser receiver.

Each will be added as a capability in a later minor version, or in v2 where it requires a framing change.
