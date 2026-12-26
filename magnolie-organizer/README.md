# Magnolie Organizer

Magnolie Organizer is a personal organizer for Linux, written in Python with
GTK 3 and WebKit2GTK. The project includes the application, translations,
packaging files, documentation, and tests.

See [LIESMICH.md](LIESMICH.md) for setup, build, testing, data protection, and
release instructions.

## Calendars on Linux Mint 27 Cinnamon

Cinnamon 6.8.7 uses Clockenstein by default. Mint normally includes it.
If it is missing, check `apt policy clockenstein-calendar` first. Where
available, `sudo apt install clockenstein-calendar` also installs the matching
`clockenstein-daemon`. Neither the Evolution application nor GNOME Online
Accounts is required for this calendar.

After an upgrade, existing calendars may still use Evolution Data Server
(EDS). `gsettings get org.cinnamon calendar-backend` shows the applet's
selected backend, not your accounts. Changing it does not migrate events.
Older Cinnamon versions may not have this key.

**Existing GNOME Online Accounts:** `gnome-online-accounts` provides the
account service; `gnome-online-accounts-gtk` is its settings interface, not
a calendar provider. If calendar access is enabled and EDS exposes the
calendar, it remains usable even with Cinnamon set to Clockenstein. To use
an existing Google account through GNOME Online Accounts in Clockenstein
2.0.9, install `gir1.2-goa-1.0` if missing and select that account in
Clockenstein. This extension is not needed for local or direct CalDAV calendars.

Clockenstein's session bus supplies a read-only event view. Edit events in
the calendar application or use Magnolie's DAV account for direct CalDAV
sync. Avoid selecting the same calendar through multiple sources. There is
no need to remove existing accounts.

## License

Magnolie Organizer is free software under the GNU General Public License
version 3 or later. See the license details in [debian/copyright](debian/copyright).
