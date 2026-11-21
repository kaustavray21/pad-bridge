# Display backend

- `mutter.py` owns the GNOME ScreenCast D-Bus lifecycle (`CreateSession`, `RecordVirtual`, `Start`, `Stop`) and waits for the stream's `PipeWireStreamAdded` node id.
- `consumer.py` attaches a minimal PipeWire consumer. Mutter only creates the virtual monitor once a consumer negotiates a format, and the consumer's caps set its size. Use `max-framerate`, never a fixed `framerate`: on GNOME 49 a fixed rate fails with "no more input formats". P1.7 replaces the fakesink with the encoder chain.
- `displayconfig.py` reads `org.gnome.Mutter.DisplayConfig` to confirm the `Meta-*` monitor exists and report its actual mode.
