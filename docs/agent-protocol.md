# Protokoll zwischen IDE und Renardo-Agent

Maßgeblich ist `src/jamcoder_agent/protocol.py` (stdlib-only, von beiden Seiten genutzt). Dort stehen in `REQUESTS`, `EVENTS` und `ITEMS` alle Anfragen und Ereignisse mit ihren Feldern.
Wer etwas ändert, ändert zuerst diese Listen. `tests/test_protocol.py` prüft dagegen: die Handler des Servers und die Felder, die sie lesen, die Anfragen der IDE, die Ereignisse des Agenten und des FakeBackends und die beiden Tabellen in diesem Dokument.

## Start

1. Die IDE wählt einen freien Port und erzeugt ein zufälliges Token (`secrets.token_hex(16)`).
2. Sie startet Renardo: `renardo --pipe [--boot]`. `--boot` ist nur nötig, wenn SuperCollider noch nicht läuft (Einstellung). Damit Renardo einen IDE-Absturz überlebt, gilt beim Start:
   - stdin ist eine Pipe, deren Schreibende Renardo **selbst** erbt (`pass_fds`). Die IDE schließt ihr Ende gleich nach der Bootstrap-Zeile. So kommt nie ein EOF, solange der Agent das Ende hält.
   - stdout und stderr gehen in die Datei `~/.cache/jamcoder/renardo.log`. Die IDE liest sie mit und zeigt sie im Log-Panel.
   - Renardo läuft in einer eigenen Sitzung (`start_new_session`), Strg+C im Terminal der IDE erreicht es nicht.
3. Sobald Renardo bereit ist, schickt die IDE über stdin **eine** Zeile, gefolgt von einer Leerzeile (`\n\n`):

   ```python
   import sys; sys.path.insert(0, "<abs. Pfad zu src>"); import jamcoder_agent; jamcoder_agent.start(port=<port>, token="<token>", keepalive_fd=<fd>)
   ```

   `keepalive_fd` ist das geerbte Schreibende der stdin-Pipe.

   Die IDE kann die Zeile sofort nach dem Start schreiben; sie liegt in der Pipe, bis Renardo stdin liest. Bereit ist Renardo, sobald der Verbindungsversuch gelingt (wiederholen bis zum Timeout).
4. `jamcoder_agent.start()` startet einen Daemon-Thread mit einem TCP-Server auf `127.0.0.1:<port>`, der eine IDE zur Zeit bedient. Danach kehrt der Aufruf sofort zurück, damit `handle_stdin()` weiterläuft.
5. Die IDE verbindet sich und sendet `hello` mit dem Token. Bei falschem Token schließt der Agent die Verbindung.
6. Reißt die Verbindung ab (IDE abgestürzt), läuft Renardo weiter. Der Agent nimmt jederzeit eine neue Verbindung an; nach gültigem `hello` ersetzt sie die alte. Eine neu gestartete IDE kann sich mit Port und Token wieder verbinden. Die IDE legt `pid`, `port`, `token` und den Pfad der Log-Datei in `~/.cache/jamcoder/session.json` ab (Rechte 0600). Beim Start probiert sie zuerst diese Sitzung und startet Renardo nur neu, wenn dort niemand antwortet.
7. Beenden: Die IDE schickt `shutdown`. Der Agent schließt `keepalive_fd`, Renardos `input()` bekommt EOF und Renardo endet über seinen normalen Weg („Quitting“). Reagiert es nicht binnen 3 s, beendet die IDE die ganze Prozessgruppe (SIGTERM, dann SIGKILL). Mit „Renardo weiterlaufen lassen“ trennt die IDE nur die Verbindung.

## Format

- JSON Lines: eine UTF-8-JSON-Nachricht pro Zeile, abgeschlossen mit `\n`.
- Anfragen der IDE: `{"id": 17, "type": "exec", ...}`
- Antworten des Agenten: `{"id": 17, "type": "result", "ok": true, ...}` oder `{"id": 17, "type": "result", "ok": false, "error": {...}}`.
- Ereignisse des Agenten (ohne `id`): `{"type": "event", "event": "notes", ...}`.
- Unbekannte Felder werden ignoriert, damit beide Seiten unabhängig wachsen können. `hello` tauscht `protocol_version` aus.

## Anfragen (IDE → Agent)

| type | Felder | Antwort |
| --- | --- | --- |
| `hello` | `token`, `protocol_version`, `client` (Name der IDE; weicht die Version ab, meldet der Agent das im Log und arbeitet weiter) | `agent_version`, `protocol_version`, `pid`, `code` (Hash über die `.py`-Dateien des Agenten beim Start, `stamp.py`; weicht er von den Dateien auf der Platte ab, rät die IDE zu Engine > Restart), `renardo_version`, `python`, `bpm` |
| `exec` | `code`, `quantize: "now" \| "bar"` | `ok`; bei Fehler `error: {type, message, line, traceback}` (`line` relativ zum Block, die IDE addiert die erste Zeile des Blocks selbst). Der Code darf Leerzeilen enthalten. Die Antwort kommt erst nach der Ausführung, bei `"bar"` also am nächsten Takt; Syntaxfehler kommen sofort. Leert `stop_all`/`panic` vorher die Clock, lautet die Antwort `error.type: "Cancelled"`. |
| `list_synths` | – | `synths: [{name, args: {name: default}, file?}]`, nach Namen sortiert, aus `SynthDefs`; `file`: die `.scd`-Datei des Synths, falls es sie gibt (`SimpleSynthDef.filename`); dazu `play` (in Renardo eine Funktion, kein SynthDef) |
| `list_attributes` | – | `attributes: [...]` (aus `Player.get_attributes()`), `effects: {name: {param: default}}` (aus `effect_manager`, ersatzweise nur die Namen aus `Player.get_fxs()`); `effect_files: {name: Pfad}`, die `.scd`, die Renardo aus der Python-Definition schreibt (`Effect.filename`, bei jedem Start neu), und `effects_source`, die Python-Datei mit allen Effekten, soweit es sie gibt |
| `list_samples` | – | `samples: {char: {description, files: [{index, name, path}]}}` aus Renardos Sample-Verzeichnis; `index` ist der Wert für `sample=`. Die Wellenform liest die IDE selbst aus `path`. |
| `list_scales` | – | `scales: {name: [Halbtöne]}` |
| `inspect` | `code` (ein Ausdruck), `count` (Standard 16, höchstens 64) | `kind` (Typname), `values` (die ersten Werte; Akkorde als Listen, Sample-Zeichen als Text), `length` (`null` bei Zufalls-Patterns), bei TimeVars `dur`. Listen, Tupel und Strings zählen als das Pattern, das Renardo daraus macht. Ein Ausdruck mit `>>` wird abgelehnt (`ValueError`), weil er einen Player starten würde. |
| `play_sample` | `char`, `index`, `pack` | `ok`; spielt das Sample einmal zum Vorhören; `pack` ist sein `spack` (0: Renardos Paket) |
| `play_file` | `path` | `ok`; spielt eine Datei eines Loop-Ordners einmal mit `loop()` |
| `stop_preview` | – | `ok`; blendet aus, was ein Vorhören gerade spielt (50 ms); ein neues Vorhören tut das auch |
| `play_synth` | `synth`, `args: {name: Zahl}` | `ok`; spielt eine kurze Tonfolge mit dem Synth. Beide Vorhör-Anfragen nutzen den versteckten Player `_ide_preview`, der nach einem Beat von selbst stoppt und weder in `players` noch in `notes` auftaucht. |
| `players` | – | `players: [{name, synth, playing, line_number, attrs: {name: repr}}]` (Werte als `repr`, auf 80 Zeichen gekürzt) |
| `set_value` | `target` (Slider-ID), `value` (Zahl) | `ok`; bewegt die Variable hinter `slider(...)`. Die IDE hängt beim Ausführen an jeden `slider(wert, min, max)`-Aufruf `_id="…"` an; dieselbe ID liefert dieselbe Variable wieder. |
| `set_attr` | `player`, `attr`, `value` (Zahl) | `ok`; wie `p1.lpf = 300`, ohne Code auszuführen |
| `player_action` | `player`, `action: "stop" \| "stop_at_bar" \| "mute" \| "solo"` | `ok`. `mute` und `solo` schalten um. `mute` setzt `amplify` auf 0 und merkt sich den alten Wert. Gestartet wird ein Player, indem die IDE seine Zeile ausführt. |
| `midi_ports` | – | `ports` (Namen der MIDI-Eingänge, ohne mido leer; es wird nichts geöffnet), `port` (der gewünschte Port, siehe `controller_port`) |
| `controller_port` | `name` (Teil eines Portnamens, leer = Standard des Controllers) | Der Controller sucht ab jetzt diesen Port; ein laufender verbindet sich innerhalb von 2 s neu. `port_name=` im Live-Code geht vor. |
| `keyboard_port` | `name` (Teil eines Portnamens, leer = eine Keystation, sonst der erste andere Eingang) | `ok`; ein laufender `LivePlay` verbindet sich sofort neu. `port_name=` im Live-Code geht vor. |
| `midi_roles` | `roles` (`{Portname ohne ALSA-Nummern: Rolle}`, Rollen: `keyboard`, `nanoKONTROL2`, `nanoKONTROL2 (no mixer)`, `APC mini`, `APC mini (no mixer)`, `Launchpad X`, `Launchpad Mini`, `controller`; „(no mixer)“ startet das Gerät mit `mixer=False`, und ein Gerät, das der Code ohne `mixer=` anlegt, folgt dieser Wahl) | `ok`; der Agent startet die Geräte selbst, sobald sie eingesteckt sind, je eines, solange kein Gerät dieser Art aus dem Code läuft. Ein Gerät, dessen Rolle sich ändert, schließt sich, wenn JamCoder es gestartet hat. Die Rolle `keyboard` setzt den Port des Keyboards. |
| `keyboard_note` | `note` (MIDI), `velocity` (1–127), `on` (true = Taste runter) | `ok`; schnell im Lese-Thread. Spielt sofort über `LivePlay`, ohne Clock; gibt es keinen, legt der Agent einen mit `pluck` an. |
| `keyboard_synth` | `synth` | `ok`; der Sound des `LivePlay` (wie `kb.synth(...)`). |
| `record` | `path` | `ok`, `recording`, `time` (Wanduhr bei Start/Stopp, für das Zusammenlegen mit einem Video); `path` nicht leer: SuperCollider nimmt die Summe (Bus 0, 2 Kanäle) als WAV in 32 Bit Float dorthin auf (`Server.record`); `""`: Stopp. |
| `keyboard_hold` | `hold` | `ok`; `true`: eine Note klingt, solange ihre Taste gedrückt ist, und blendet danach in `kb.release` Sekunden aus (Standard); `false`: die eigene Länge des Synths (`sus`). |
| `keyboard_record` | `action: "start" \| "stop" \| "cancel" \| "toggle"`, optional `click` (Standard true: ein `blip` auf jedem Beat des Einzählers, auf der Eins höher, über einen eigenen Player `_live_click`) | `start`: `ok`, `start` (Beat), `beats_per_bar`; aufgenommen wird ab dem nächsten Takt (weniger als ein halber Takt bis dahin: einer mehr), davor ist Einzähler. `stop`: `ok`, `notes: [{beat, note, velocity, length}]` relativ zum Start in Beats, `bars` (ganze Takte), `beats_per_bar`. Zeit ist der hörbare Beat (siehe renardo-internals). |
| `launcher` | `columns: [player]`, `lights: [[column, row, state, colour]]`, optional `device`, optional `members: {Gruppenspalte: [player]}` (die Player einer Gruppe laut Text; sie stehen für die Gruppe ein, solange ihre Zeile noch nicht lief) | `ok`; das Raster des Launchers für einen Controller, der es zeigt (ein Pad-Controller, `launch_grid.py`, z. B. APC mini; ein nanoKONTROL2 mit `auto=True` nimmt nur die Spalten für seine Kanäle): die Fader 1–8 folgen den Playern der Spalten der gezeigten Seite (über `amplify`), die Pads leuchten nach `state` (`off`, `clip`, `starting`, `playing`, `partly`, `stopping`, `error`) und `colour`. Ohne solchen Controller tut es nichts |
| `controller_learn` | optional `cancel: true`, optional `device` | Der Agent hört auf jedes Gerät, das lernen kann (das genannte oder gezeigte zuerst, die übrigen, das Keyboard); das zuerst bewegte antwortet, die anderen hören auf. Die Antwort kommt erst, wenn ein Regler bewegt wird: `kind: "knob" \| "fader" \| "cc"`, `number` (beim nanoKONTROL2 die Nummer in `nkp[...]`/`nkf[...]` auf der aktuellen Parameter-Seite) und, wo das Gerät ihn nennt, `control`: der Name im Live-Code (`"apf[2]"`, `"kb.cc(7)"`); ohne `control` gilt `nkp`/`nkf`. Nach 20 s `error.type: "Timeout"`; eine neue Anfrage oder `cancel` beantwortet die alte mit `"Cancelled"`. |
| `stop_all` | – | `ok` (`Clock.clear()`) |
| `panic` | – | `ok` (`Clock.clear()` und `Server.freeAllNodes()`) |
| `shutdown` | – | `ok`, `released` (ob ein `keepalive_fd` geschlossen wurde). Renardo endet danach von selbst. |
| `controller_control` | `kind: "knob" \| "fader"` (beim eigenen Controller der Name der Gruppe), `strip` (1–8, beim eigenen die Nummer in der Gruppe), `value` (0..1), optional `device` (der `name` des Geräts; ohne: das zuletzt angelegte) | `ok`; wirkt wie ein Regler am Bildschirm (kein Soft Takeover, die Hardware muss den Wert danach abholen). Ohne Controller `error.type: "LookupError"`. |
| `controller_button` | `button`, `pressed` (Standard `true`), optional `device` | `ok`; wirkt wie die Hardware-Taste. Namen: `s1`–`s8`, `m1`–`m8`, `r1`–`r8`, `cycle`, `track_prev`, `track_next`, `play`, `stop`, `rew`, `ff`, `rec`, `marker_set`, `marker_prev`, `marker_next`; beim eigenen Controller `gruppe:nummer`, z. B. `pads:3`. |
| `subscribe` | `events: ["notes", "clock", "players", "log", "server", "controller", "osc"]` | `ok`, `events`. Ersetzt die Auswahl. Ohne `subscribe` kommen alle Ereignisse außer `notes` und `osc`. Die IDE abonniert `osc` nur, solange der OSC-Strom gezeigt wird. |

## Ereignisse (Agent → IDE)

| event | Felder | Häufigkeit |
| --- | --- | --- |
| `notes` | `items: [{player, synth, n, sec, pitch}]`, `latency`. `n` ist der Ereigniszähler des Players (`event_n`); in einem Pattern klingt das Element `n` modulo Länge. `sec`: Klangdauer in Sekunden (`sus` × Beat-Dauer). `pitch`: MIDI-Noten (mehrere bei einem Akkord); fehlt bei Sample-Playern (`play`, `loop`). | gebündelt, höchstens alle ~30 ms; nur nach `subscribe` |
| `osc` | `items: [{t, ahead, lines}]`, `dropped`. Was Renardo an scsynth schickt, eine Zeile je OSC-Nachricht (Bündel ausgepackt, Zahlen auf 4 Stellen), z. B. `/s_new pluck 1001 0 1 freq 261.6`. `t`: Sendezeit (`time.time()`), `ahead`: wie weit das Bündel im Voraus geplant ist (sonst `null`). `dropped`: Nachrichten über der Grenze von 2000 je Paket. | gebündelt alle ~100 ms; nur nach `subscribe` |
| `keyboard` | `present`, und solange es einen `LivePlay` gibt: `port`, `connected`, `synth`, `hold`, `transpose`, `pressed` (Tasten, die gerade unten sind, MIDI und IDE), `recent` (die letzten 8 Noten), `played` (Anzahl), `recording` (`""`, `"armed"` im Einzähler, `"on"`), `recorded` (Anzahl der Noten der laufenden Aufnahme). `dock` wie bei `controller`. | bei Änderung, höchstens alle ~60 ms |
| `recorded` | `notes`, `bars`, `beats_per_bar` wie bei `keyboard_record` „stop“ | jedes Mal, wenn eine Aufnahme endet, auch per REC am nanoKONTROL2; die IDE fügt sie als Player ein |
| `launch` | `pad: [column, row]`, `track: column` oder `scene: row` (1-basiert, Zeile 1 oben), `other` (Shift gehalten), `device` (der `name` des Geräts) | bei jedem Druck auf ein Pad, eine Spur- oder Szenentaste eines Pad-Controllers (APC mini, Launchpads, eigene `GridController`); die IDE führt den Clip aus, stoppt die Spalte oder startet die Zeile |
| `clock` | `bpm`, `beat` (0-basiert im Takt), `bar` (1-basiert), `beats_per_bar`, `latency`, `scale` (Name von `Scale.default`, "" ohne Namen), `scale_steps` (seine Halbtöne), `root` (`Root.default` in Halbtönen) | bei jedem Beat; die Clock ist dem Klang um `latency` Sekunden voraus. Die drei Scale-Felder fehlen, wenn sie nicht lesbar sind (TimeVar, andere Stimmung). |
| `players` | `players: [{name, synth, stopping, muted, solo}]`, nur laufende Player (also ohne die Attribute der Antwort auf `players`) | bei Änderungen (Abfrage alle 200 ms) |
| `server` | `avg_cpu`, `peak_cpu`, `synths`, `ugens` | etwa jede Sekunde (aus scsynths `/status.reply`) |
| `log` | `level`, `text` | bei Bedarf; nur eigene Meldungen des Agenten. Ohne verbundene IDE gehen sie als `[ide-agent] …` nach stdout. |
| `controller` | `present`, `name` (eindeutig pro Gerät, z. B. „nanoKONTROL2“, „APC mini mk2“, bei zweien gleicher Art „… 2“; ein Ereignis pro Gerät, das zuletzt angelegte zuletzt; `present: false` kommt mit dem `name` des verschwundenen); dazu `device`, `connected` (Hardware angeschlossen), `port` (Name des MIDI-Ports), `recording` (eine Tastatur-Aufnahme läuft oder zählt ein, für die REC-LED), `bindings: {player: channel}`, `mode: "mixer" \| "param"`, `page`, `bank`, `pages` (alle 1-basiert), `buttons: {name: Tooltip}` und `strips` (8 Stück): `{channel, player, knob, fader, s, m, r}`. `knob`/`fader`: `{value` (0..1 oder `null`), `untouched`, `text`, `linked}`. `s`/`m`/`r` sind die LED-Zustände. Ein eigener Controller (`Controller(...)`, `midi_controller.py`) hat `mode: "custom"`, leere `strips` und dafür `groups`: `[{name, type: "knob" \| "fader" \| "button", controls}]`, jedes Control `{label, value, untouched, text, linked, lit}`; beim nanoKONTROL2 ist `groups` leer. Die IDE zeigt jedes Gerät (angedockte mit einem Reiter je Gerät); das zuletzt angelegte ist vorgewählt. Ein Pad-Controller (`launch_grid.py`: APC mini, Launchpad X, Launchpad Mini, eigene Klassen) hat `kind: "grid"`, `faders` (Werte 0..1, bei `master` der letzte für alle), `shift` (gehalten), `columns` (die Player der Spalten, wie vom Launcher gesetzt) und `layout`, `page` (beim Raster `[Spaltenseite, Zeilenseite]` ab 0; beim nanoKONTROL2 die Parameter-Seite) (Größe und Tasten des Geräts: `columns`, `rows`, `tracks`, `tracks_at` mit "bottom" oder "top", `scenes`, `shift`, `faders`, `master`). `bound` (`{Spur: Name}`, im Code gebunden mit `ctrl[n].bind(...)` oder `ctrl.strips(...)`, Player oder Group) und `auto` (die übrigen Spuren folgen dem Text, wie der Launcher ihn ordnet; beim nanoKONTROL2 nur mit `auto=True`) gelten für nanoKONTROL2 und Pad-Controller gleich. `dock`: `true` angedockt, `false` im eigenen Fenster, `null` überlässt es der IDE (das `dock=` im Code). `mixer`: `false`, wenn das Gerät nicht mischt (Rolle „… (no mixer)“ oder `mixer=False`): seine Regler sind frei für eigene Zuordnungen (nanoKONTROL2 nur im Parameter-Modus, Fader der APC als `apf[1]`…). | bei Änderungen (Abfrage alle 60 ms) und einmal nach jedem Verbindungsaufbau; `present: false`, wenn der Controller verschwindet |

Noten-Ereignisse entstehen `latency` Sekunden vor dem Klang. Die IDE zeigt das Highlight um `latency` verzögert an.

## Stand der Umsetzung

Alle Anfragen und Ereignisse der Tabellen sind umgesetzt. Eine unbekannte Anfrage beantwortet der Agent mit `error.type: "UnknownRequest"`.

## Sicherheit

- Der Server hört nur auf `127.0.0.1`. Das Token verhindert, dass andere lokale Programme Code einschleusen.
- Für die spätere Zusammenarbeit im Netz spricht **nicht** der Agent mit dem Netz, sondern die Host-IDE. Sie entscheidet, welche fremden Ausführungen sie weiterreicht.
