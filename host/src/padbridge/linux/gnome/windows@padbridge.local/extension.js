// Answers one question for Konkatter: is the window of these processes on that monitor?
import Gio from 'gi://Gio';
import Meta from 'gi://Meta';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const NAME = 'local.padbridge.Windows';
const PATH = '/local/padbridge/Windows';
const XML = `<node><interface name="${NAME}">
  <method name="IsOn">
    <arg type="s" direction="in" name="connector"/>
    <arg type="au" direction="in" name="pids"/>
    <arg type="s" direction="out" name="answer"/>
  </method>
  <signal name="Changed"/>
</interface></node>`;

export default class PadBridgeWindows extends Extension {
    enable() {
        this._bus = Gio.DBusExportedObject.wrapJSObject(XML, this);
        this._bus.export(Gio.DBus.session, PATH);
        this._name = Gio.bus_own_name_on_connection(
            Gio.DBus.session, NAME, Gio.BusNameOwnerFlags.NONE, null, null);
        const changed = () => this._bus.emit_signal('Changed', null);
        global.display.connectObject(
            'window-entered-monitor', changed,
            'notify::focus-window', changed, this);
    }

    disable() {
        global.display.disconnectObject(this);
        Gio.bus_unown_name(this._name);
        this._bus.unexport();
        this._bus = null;
    }

    // 'yes', 'no', or 'unknown' without such a window. The one used last counts.
    IsOn(connector, pids) {
        const monitor = global.backend.get_monitor_manager().get_monitor_for_connector(connector);
        const window = global.display.get_tab_list(Meta.TabList.NORMAL_ALL, null)
            .find(w => pids.includes(w.get_pid()));
        if (!window)
            return 'unknown';
        return monitor >= 0 && window.get_monitor() === monitor ? 'yes' : 'no';
    }
}
