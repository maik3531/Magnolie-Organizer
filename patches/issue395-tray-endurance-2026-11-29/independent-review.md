# Unabhängige Prüfung des Folgepatchs

Geprüfter Quellcommit: `177ab46fa24d15b390086f149c9c7bab868f205b`.

Die unabhängige lesende Prüfung bestätigte den Aufbau mit live geprüften
Bestandszahlen, realem SaveACK vor der Dateibasis, abschnittsweiser vollständiger
Inhaltsprüfung, Quellmanifest, getrennter aktiver Messzeit und Messung im
verborgenen Zustand ohne JavaScript-Aufrufe. Keine Produktänderung enthalten.

Zwei im Review gefundene Randfälle wurden korrigiert und am finalen Quellstand
erneut gelesen:

1. Ein langsamer letzter Ansichtswechsel oder ein Ressourcensample über der
   Leerlaufgrenze kann den abschließenden Idle-Messpunkt nicht mehr auslassen.
   Es folgt mindestens eine Sekunde verborgener Zustand und immer ein
   ausdrücklicher Idle-Endpunkt vor Restore. Ein Test deckt das Überschreiten
   der Grenze während der Ressourcenerfassung ab.
2. Nach dem zeitlich begrenzten Thread-Join wird der tatsächliche Threadstatus
   geprüft. Ein weiterhin lebender Prüfthread verhindert die Entfernung des
   Testprofils und einen erfolgreichen Bereinigungsbeleg.

Zusätzlich wird ein noch vor dem Entfernen des WebKit-Beobachters zugestellter
Rendererabbruch auch nach dem zunächst erfolgreichen Abschluss als Fehler
behandelt. Der gezielte abschließende Review fand für diese Änderungen keinen
verbleibenden Blocker. Er führte keine zusätzlichen Tests und keinen nativen
GTK-/Monatslauf aus. Die nativen Grenzen bleiben in STATUS.json offen.
