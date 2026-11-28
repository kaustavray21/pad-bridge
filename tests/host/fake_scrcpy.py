"""Stand-in for scrcpy's server in tests (protocol as in scrcpy v5.0.1).

argv: port, control-log path, then the server's key=value options. Sends a session packet
(64x48), a config packet, a keyframe and a delta on video; two PCM chunks on audio; writes
every control message it receives to the log (hex, one per read).
"""

import socket
import struct
import sys

port, control_log = int(sys.argv[1]), sys.argv[2]
opts = dict(a.split("=", 1) for a in sys.argv[3:] if "=" in a)
kinds = [k for k in ("video", "audio", "control") if opts.get(k) == "true"]
srv = socket.socket()
srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
srv.bind(("127.0.0.1", port))
srv.listen(4)
print("[server] INFO: New display: 64x48/240 (id=7)", flush=True)
socks = {}
for i, kind in enumerate(kinds):
    conn, _ = srv.accept()
    if i == 0:
        conn.sendall(b"\0")
    socks[kind] = conn
first = socks[kinds[0]]
first.sendall(b"FakePad".ljust(64, b"\0"))


def media(sock, data, key=False, config=False, pts=1000):
    value = pts | (1 << 61 if key else 0) | (1 << 62 if config else 0)
    sock.sendall(struct.pack(">QI", value, len(data)) + data)


if "video" in socks:
    v = socks["video"]
    v.sendall(struct.pack(">I", 0x68323634))
    v.sendall(struct.pack(">I", 1 << 31) + struct.pack(">II", 64, 48))
    media(v, b"\0\0\0\1\x67SPS", config=True)
    media(v, b"\0\0\0\1\x65KEY", key=True)
    media(v, b"\0\0\0\1\x41DELTA")
if "audio" in socks:
    a = socks["audio"]
    a.sendall(struct.pack(">I", 0x00726177))
    media(a, b"\1\0" * 2048)
    media(a, b"\2\0" * 2048)
if "control" in socks:
    c = socks["control"]
    with open(control_log, "w") as log:
        while data := c.recv(4096):
            log.write(data.hex() + "\n")
            log.flush()
else:
    first.recv(1)  # until the client closes
