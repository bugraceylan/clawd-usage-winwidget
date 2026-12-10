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
- 7-day chart of the session and week limits (every `/usage` reply is a sample in
  `~/.local/share/clawd-widget/usage-history.json`); hover it for the values and the
  busiest project of that hour. Under it, the top projects of the week, estimated from
  the tokens and model prices in `~/.claude/projects` transcripts.
- CPU, RAM and GPU memory load under the limit bars: `/proc/stat`, `/proc/meminfo`,
  `nvidia-smi` for NVIDIA cards and `/sys/class/drm` for AMD. Hover for the details.
- Settings window (gear in the header, or the tray menu): language, skin, what the
  window shows, always on top, workspaces, tray label, probe interval, bar colour
  thresholds, which graphics card. Changes apply at once.
- Languages: English, Türkçe, Русский, Français, Português (Brasil), Español.

Not yet: weather/sky, holiday themes, reminders, chat. Autostart and the `.deb` live in `linux/packaging/`.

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
| `language` | `en` | `en`, `tr`, `ru`, `fr`, `pt-BR`, `es` |
| `show_history` | `true` | 7-day chart and top projects |
| `show_system` | `true` | CPU, RAM and GPU memory row |
| `show_session_list` | `true` | one row per running session |
| `show_stats` | `true` | last 24 hours / 7 days blocks |
| `sys_gpu` | `""` | several graphics cards: part of the name of the one to show |
| `warn_percent` / `crit_percent` | `60` / `85` | bars turn yellow / red |

## Tests

```sh
cd linux && python3 -m unittest discover -s tests
```
