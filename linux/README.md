# Clawd Usage for Linux

A Linux port of the widget: Claude Code limits, live sessions and Clawd, as a small
always-on-top GTK window plus a tray icon. Python 3 + GTK 3, system packages only.
Built against [docs/PORTING.md](../docs/PORTING.md); tested on Debian with XFCE.

![preview](../docs/linux-preview.png)

## Run it from the repo

```sh
sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-ayatanaappindicator3-0.1
cd linux
python3 -m clawd_widget            # --hidden starts in the tray
```

`claude` must be installed and logged in. The widget finds it on `PATH`, in
`~/.local/bin`, `~/.claude/local` or `~/.npm-global/bin`; otherwise set
`claude_path` in the config.

## What's in this version

- Session, week and Fable-week limits from `claude -p /usage` (no tokens), every 60 s,
  last result cached and marked stale when a probe fails.
- Last 24 h / 7 days blocks, unknown metric lines kept as is.
- Live sessions from `~/.claude/sessions/*.json`, counted only when the pid is a running
  Claude Code process (checked in `/proc`), with the working / waiting / idle list.
- Clawd in the same block-glyph pixel art, with the Claude Code click animations,
  moods (sleep in the sand, idle, work, wait, dead), the "session finished" jump and the
  window-reset confetti. Every skin from `skins/`.
- Hearts, bar colours, status.claude.com line.
- Tray icon (AppIndicator, or the legacy XFCE systray as a fallback): show/hide,
  refresh, skin, always on top, quit. Right-click the widget for the same menu; drag
  it anywhere, the position is remembered.

Not yet: settings window, history chart, system load, translations, weather/sky,
holiday themes, reminders, chat. Autostart and the `.deb` live in `linux/packaging/`.

## Config

`${XDG_CONFIG_HOME:-~/.config}/clawd-widget/config.json` (written on first change):

| key | default | |
|---|---|---|
| `skin` | `classic` | a file name from `skins/`; your own go in `~/.config/clawd-widget/skins/` |
| `always_on_top` | `true` | |
| `sticky` | `true` | show on every workspace |
| `usage_interval` | `60` | seconds between `/usage` probes |
| `claude_path` | `""` | path to `claude` if it isn't found |
| `tray` | `auto` | `appindicator`, `statusicon` or `none` |
| `tray_label` | `true` | show the session percent next to the tray icon |
| `status_check` | `true` | status.claude.com |

## Tests

```sh
cd linux && python3 -m unittest discover -s tests
```
