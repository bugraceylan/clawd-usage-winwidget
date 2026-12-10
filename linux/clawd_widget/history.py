"""Seven days of the 5-hour and weekly percentages, and which projects spent the most.

Every /usage reply becomes a sample [unix minute, session %, week %] (-1: no
value) in usage-history.json. Projects come from Claude Code's transcripts in
~/.claude/projects: tokens weighted by the model's price, so the shares roughly
follow what eats the limits. The scan runs in a background thread and only reads
what was appended since the last one. draw_chart() paints the chart with cairo;
point_caption() describes the moment under the mouse.
"""

import json
import math
import os
import re
import threading
import time
from datetime import datetime, timedelta

KEEP_DAYS = 8
STEP_MINUTES = 5      # an unchanged value is sampled this often
GAP_MINUTES = 20      # a longer pause between samples: the widget was off, the line breaks
PROJ_SCAN_MINUTES = 15

COLORS = {'session': (0x4A / 255, 0xDE / 255, 0x80 / 255),
          'week': (0x60 / 255, 0xA5 / 255, 0xFA / 255),
          'project': (0xD7 / 255, 0x77 / 255, 0x57 / 255)}

# Price of a million input tokens; the first match wins, so versions go first.
PRICES = [('fable', 10), ('mythos', 10), ('opus-5-5', 4), ('opus', 5),
          ('sonnet-5', 2), ('sonnet', 3), ('haiku-5', 0.1), ('haiku', 1)]
# Cache writes, cache reads and output relative to input.
KINDS = [('input_tokens', 1), ('cache_creation_input_tokens', 1.25),
         ('cache_read_input_tokens', 0.1), ('output_tokens', 5)]


def data_dir():
    d = os.path.join(os.environ.get('XDG_DATA_HOME') or os.path.expanduser('~/.local/share'), 'clawd-widget')
    os.makedirs(d, exist_ok=True)
    return d


def claude_dir():
    return os.environ.get('CLAUDE_CONFIG_DIR') or os.path.expanduser('~/.claude')


def unix_minute(t=None):
    return int((time.time() if t is None else t) // 60)


class History:
    def __init__(self, path=None):
        self.path = path or os.path.join(data_dir(), 'usage-history.json')
        self.samples = []
        self.load()
        self.proj = None          # {'total': {name: w}, 'hours': {hour: {name: w}}, 'paths': {name: cwd}}
        self.proj_at = 0.0
        self._proj_try = 0.0
        self._proj_cache = {}
        self._proj_thread = None
        self._lock = threading.Lock()

    # ---------------------------------------------------------- samples ----
    def load(self):
        try:
            with open(self.path, encoding='utf-8') as f:
                raw = json.load(f)
            self.samples = [[int(s[0]), int(s[1]), int(s[2])] for s in raw.get('samples', [])]
        except (OSError, ValueError, TypeError, IndexError):
            self.samples = []

    def save(self):
        cut = unix_minute() - KEEP_DAYS * 1440
        self.samples = [s for s in self.samples if s[0] >= cut]
        tmp = self.path + '.tmp'
        try:
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump({'samples': self.samples}, f, separators=(',', ':'))
            os.replace(tmp, self.path)
        except OSError:
            pass

    def add(self, session, week, now=None):
        """Called with every /usage reply; None means no value."""
        s = -1 if session is None else int(session)
        w = -1 if week is None else int(week)
        now = unix_minute(now)
        if self.samples:
            last = self.samples[-1]
            if last[1] == s and last[2] == w and now - last[0] < STEP_MINUTES:
                return False
        self.samples.append([now, s, w])
        self.save()
        return True

    def sample_at(self, minute):
        """Nearest sample at or before the minute, if not older than the gap."""
        lo, hi, hit = 0, len(self.samples) - 1, None
        while lo <= hi:
            mid = (lo + hi) // 2
            if self.samples[mid][0] <= minute:
                hit, lo = self.samples[mid], mid + 1
            else:
                hi = mid - 1
        if hit and minute - hit[0] <= GAP_MINUTES:
            return hit
        return None

    # --------------------------------------------------------- projects ----
    def maybe_scan_projects(self, on_done=None):
        """Start a background scan if the last one is old enough."""
        if self._proj_thread and self._proj_thread.is_alive():
            return
        if time.time() - self._proj_try < PROJ_SCAN_MINUTES * 60:
            return
        self._proj_try = time.time()

        def run():
            try:
                r = scan_projects(os.path.join(claude_dir(), 'projects'), self._proj_cache,
                                  unix_minute() - 7 * 1440)
                with self._lock:
                    self.proj, self.proj_at = r, time.time()
            except Exception:  # a failed scan is tried again next time
                pass
            if on_done:
                on_done()
        self._proj_thread = threading.Thread(target=run, name='projscan', daemon=True)
        self._proj_thread.start()

    def top_projects(self, n=4):
        """[(name, share %, path)] of the week, largest first."""
        with self._lock:
            p = self.proj
        if not p:
            return None
        total = sum(p['total'].values())
        if total <= 0:
            return []
        top = sorted(p['total'].items(), key=lambda kv: -kv[1])[:n]
        return [(k, 100.0 * v / total, p['paths'].get(k, k)) for k, v in top]

    def busiest_at(self, minute):
        with self._lock:
            p = self.proj
        if not p:
            return None
        by = p['hours'].get(minute // 60)
        return max(by.items(), key=lambda kv: kv[1])[0] if by else None


_rx_cwd = re.compile(r'"cwd":"((?:[^"\\]|\\.)*)"')
_rx_id = re.compile(r'"id":"(msg_[^"]+)"')
_rx_model = re.compile(r'"model":"([^"]+)"')
_rx_ts = re.compile(r'"timestamp":"([^"]+)"')
_rx_kind = {k: re.compile('"' + k + r'":(\d+)') for k, _ in KINDS}


def _parse_ts(s):
    try:
        return datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp()
    except ValueError:
        return None


def scan_projects(root, cache, since):
    """Tokens of every assistant reply since `since` (unix minute), by project and hour."""
    first_hour = since // 60
    since_ts = since * 60
    seen = set()
    if os.path.isdir(root):
        for pd in os.scandir(root):
            if not pd.is_dir():
                continue
            for dirpath, _, files in os.walk(pd.path):
                for fn in files:
                    if not fn.endswith('.jsonl'):
                        continue
                    path = os.path.join(dirpath, fn)
                    try:
                        st = os.stat(path)
                    except OSError:
                        continue
                    if st.st_mtime < since_ts:
                        continue
                    seen.add(path)
                    c = cache.get(path)
                    if not c or st.st_size < c['pos']:
                        c = {'pos': 0, 'ids': set(), 'dir': pd.name, 'cwd': None, 'w': {}}
                        cache[path] = c
                    if st.st_size == c['pos']:
                        continue
                    try:
                        with open(path, 'rb') as f:
                            f.seek(c['pos'])
                            data = f.read()
                    except OSError:
                        continue
                    end = data.rfind(b'\n')   # a line still being written waits for the next scan
                    if end < 0:
                        continue
                    data = data[:end + 1]
                    c['pos'] += len(data)
                    for line in data.decode('utf-8', 'replace').split('\n'):
                        if not c['cwd']:
                            m = _rx_cwd.search(line)
                            if m:
                                c['cwd'] = m.group(1).replace('\\\\', '\\')
                        if '"usage":{"input_tokens"' not in line:
                            continue
                        m = _rx_id.search(line)
                        if m:
                            if m.group(1) in c['ids']:
                                continue
                            c['ids'].add(m.group(1))
                        m = _rx_model.search(line)
                        model = m.group(1) if m else ''
                        if model == '<synthetic>':
                            continue
                        m = _rx_ts.search(line)
                        at = _parse_ts(m.group(1)) if m else None
                        if at is None:
                            continue
                        hour = int(at // 3600)
                        if hour < first_hour:
                            continue
                        price = next((p for k, p in PRICES if k in model), 3)
                        tok = 0.0
                        for k, mult in KINDS:
                            m = _rx_kind[k].search(line)
                            if m:
                                tok += mult * float(m.group(1))
                        c['w'][hour] = c['w'].get(hour, 0.0) + price * tok
    for k in [k for k in cache if k not in seen]:   # transcripts that fell out of the week
        del cache[k]

    cwds = {}
    for c in cache.values():
        if c['cwd'] and c['dir'] not in cwds:
            cwds[c['dir']] = c['cwd']
    home = os.path.expanduser('~').rstrip('/')
    r = {'total': {}, 'hours': {}, 'paths': {}}
    for c in list(cache.values()):
        cwd = cwds.get(c['dir']) or c['dir']
        name = '~' if cwd.rstrip('/') == home else (os.path.basename(cwd.rstrip('/')) or cwd)
        r['paths'][name] = cwd
        for h, w in c['w'].items():
            if h < first_hour:
                continue
            r['total'][name] = r['total'].get(name, 0.0) + w
            r['hours'].setdefault(h, {})
            r['hours'][h][name] = r['hours'][h].get(name, 0.0) + w
    return r


# ------------------------------------------------------------- drawing ----
def chart_range(now=None):
    t1 = unix_minute(now)
    return t1 - 7 * 1440, t1


def draw_chart(cr, x, y, w, h, hist, day_name, now=None, cursor_x=None, font_size=8):
    """Both lines over 7 days in the box (x, y, w, h); weekday names under it (font_size high).

    day_name(datetime) -> short weekday name in the UI language.
    Returns the total height used (chart + day labels).
    """
    t0, t1 = chart_range(now)
    span = float(t1 - t0)
    tx = lambda m: x + w * (m - t0) / span
    vy = lambda v: y + 1 + (h - 2) * (1 - min(100, v) / 100.0)

    cr.save()
    # Midnights and weekday names under each day.
    cr.set_font_size(font_size)
    day = (datetime.fromtimestamp(t0 * 60) + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    nowdt = datetime.fromtimestamp(t1 * 60)
    prev_x = x
    while True:
        dx = tx(int(day.timestamp() // 60)) if day < nowdt else x + w
        name = day_name(day - timedelta(days=1))
        if dx - prev_x >= 14:
            ext = cr.text_extents(name)
            cr.set_source_rgba(0x52 / 255, 0x52 / 255, 0x5B / 255, 1)
            cr.move_to(prev_x + (dx - prev_x - ext.x_advance) / 2, y + h + font_size + 2)
            cr.show_text(name)
        if day >= nowdt:
            break
        cr.set_source_rgba(1, 1, 1, 0.10)
        cr.set_line_width(1)
        cr.move_to(int(dx) + 0.5, y)
        cr.line_to(int(dx) + 0.5, y + h)
        cr.stroke()
        prev_x = dx
        day += timedelta(days=1)

    # Runs of samples without gaps; the week below, the 5-hour line with its area on top.
    for col, key in ((2, 'week'), (1, 'session')):
        runs, run, prev_t = [], [], None
        for s in hist.samples:
            if s[0] < t0:
                continue
            v = s[col]
            if v < 0 or (prev_t is not None and s[0] - prev_t > GAP_MINUTES):
                if run:
                    runs.append(run)
                run = []
            prev_t = s[0]
            if v >= 0:
                run.append((tx(s[0]), vy(v)))
        if run:
            runs.append(run)
        r, g, b = COLORS[key]
        for run in runs:
            pts = run if len(run) > 1 else run + [(run[0][0] + 1, run[0][1])]
            if key == 'session':
                cr.move_to(pts[0][0], y + h)
                for px, py in pts:
                    cr.line_to(px, py)
                cr.line_to(pts[-1][0], y + h)
                cr.close_path()
                cr.set_source_rgba(r, g, b, 0.15)
                cr.fill()
            cr.move_to(*pts[0])
            for p in pts[1:]:
                cr.line_to(*p)
            cr.set_source_rgba(r, g, b, 1)
            cr.set_line_width(1.2)
            cr.set_line_join(1)  # round
            cr.stroke()

    if cursor_x is not None:
        cx = max(x, min(x + w, cursor_x))
        cr.set_source_rgba(1, 1, 1, 0.4)
        cr.set_line_width(1)
        cr.move_to(int(cx) + 0.5, y)
        cr.line_to(int(cx) + 0.5, y + h)
        cr.stroke()
    cr.restore()
    return h + font_size + 4


def minute_at(x, chart_x, chart_w, now=None):
    t0, t1 = chart_range(now)
    x = max(0.0, min(chart_w, x - chart_x))
    return int(t0 + (t1 - t0) * x / chart_w)


def point_caption(hist, minute, t, day_name):
    """'Mon 14:20 · 5h 42% · week 18% · project' for the moment under the mouse."""
    at = datetime.fromtimestamp(minute * 60)
    parts = ['%s %s' % (day_name(at), at.strftime('%H:%M'))]
    s = hist.sample_at(minute)
    if s:
        if s[1] >= 0:
            parts.append('%s %s' % (t('hist.session'), t('pct').format(s[1])))
        if s[2] >= 0:
            parts.append('%s %s' % (t('hist.week'), t('pct').format(s[2])))
    else:
        parts.append(t('noData'))
    busy = hist.busiest_at(minute)
    if busy:
        parts.append(busy)
    return '  ·  '.join(parts)
