"""System load: CPU, RAM and GPU memory of this computer.

Read every two seconds in a background thread so a slow nvidia-smi never stalls
the window. CPU comes from /proc/stat (the difference between two reads), RAM
from /proc/meminfo (MemTotal - MemAvailable, what `free` calls used), GPU memory
from nvidia-smi for NVIDIA cards and from /sys/class/drm for AMD (amdgpu).
With several cards the one with the most memory is shown; config key sysGpu
picks another by part of its name.
"""

import glob
import os
import shutil
import subprocess
import threading
import time

EVERY_SECONDS = 2


def _read_cpu_times():
    with open('/proc/stat') as f:
        parts = f.readline().split()
    vals = [int(v) for v in parts[1:]]
    idle = vals[3] + (vals[4] if len(vals) > 4 else 0)  # idle + iowait
    return sum(vals[:8]), idle


def read_ram():
    """(used bytes, total bytes) or (None, None)."""
    info = {}
    try:
        with open('/proc/meminfo') as f:
            for line in f:
                k, _, rest = line.partition(':')
                info[k] = int(rest.split()[0]) * 1024
    except (OSError, ValueError, IndexError):
        return None, None
    total = info.get('MemTotal')
    avail = info.get('MemAvailable', info.get('MemFree'))
    if not total or avail is None:
        return None, None
    return total - avail, total


def _nvidia_gpus():
    exe = shutil.which('nvidia-smi')
    if not exe:
        return []
    try:
        out = subprocess.run(
            [exe, '--query-gpu=name,memory.used,memory.total,utilization.gpu',
             '--format=csv,noheader,nounits'],
            capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    gpus = []
    for line in out.strip().splitlines():
        p = [x.strip() for x in line.split(',')]
        if len(p) < 3:
            continue
        try:
            util = float(p[3]) if len(p) > 3 and p[3] not in ('', '[N/A]') else None
            gpus.append({'name': p[0], 'used': float(p[1]) * 1048576,
                         'total': float(p[2]) * 1048576, 'util': util})
        except ValueError:
            continue
    return gpus


def _drm_gpus():
    """AMD cards: amdgpu exposes VRAM use in sysfs."""
    gpus = []
    for dev in sorted(glob.glob('/sys/class/drm/card[0-9]*/device')):
        try:
            with open(os.path.join(dev, 'mem_info_vram_total')) as f:
                total = float(f.read())
            with open(os.path.join(dev, 'mem_info_vram_used')) as f:
                used = float(f.read())
        except (OSError, ValueError):
            continue
        util = None
        try:
            with open(os.path.join(dev, 'gpu_busy_percent')) as f:
                util = float(f.read())
        except (OSError, ValueError):
            pass
        name = 'AMD GPU'
        try:
            with open(os.path.join(dev, 'product_name')) as f:
                name = f.read().strip() or name
        except OSError:
            pass
        gpus.append({'name': name, 'used': used, 'total': total, 'util': util})
    return gpus


def read_gpus():
    return _nvidia_gpus() + _drm_gpus()


def select_gpu(gpus, prefer=None):
    gpus = [g for g in gpus if g and g.get('total', 0) > 0]
    if not gpus:
        return None
    if prefer:
        hit = [g for g in gpus if prefer.lower() in g['name'].lower()]
        if hit:
            return hit[0]
    return max(gpus, key=lambda g: g['total'])


class SysLoad:
    """Background reader; snapshot() gives the latest values."""

    def __init__(self, every=EVERY_SECONDS):
        self.every = every
        self._lock = threading.Lock()
        self._state = {'at': 0.0, 'cpu': None, 'ram_used': None, 'ram_total': None, 'gpus': []}
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name='sysload', daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _run(self):
        prev = None
        while not self._stop.is_set():
            cpu = None
            try:
                cur = _read_cpu_times()
                if prev and cur[0] > prev[0]:
                    dt = cur[0] - prev[0]
                    cpu = max(0.0, min(100.0, 100.0 * (1 - (cur[1] - prev[1]) / dt)))
                prev = cur
            except (OSError, ValueError, IndexError):
                pass
            used, total = read_ram()
            gpus = read_gpus()
            with self._lock:
                if cpu is not None or self._state['cpu'] is None:
                    self._state['cpu'] = cpu
                self._state.update(ram_used=used, ram_total=total, gpus=gpus, at=time.time())
            self._stop.wait(self.every)

    def snapshot(self, prefer_gpu=None):
        """{'cpu': %, 'ram': %, 'gpu': %, 'ram_used', 'ram_total', 'gpu_info', 'gpus'}; None where unknown or stale."""
        with self._lock:
            st = dict(self._state)
        fresh = time.time() - st['at'] < 5 * self.every + 5
        r = {'cpu': None, 'ram': None, 'gpu': None, 'ram_used': None, 'ram_total': None,
             'gpu_info': None, 'gpus': st['gpus'] if fresh else []}
        if not fresh:
            return r
        r['cpu'] = st['cpu']
        if st['ram_total']:
            r['ram_used'], r['ram_total'] = st['ram_used'], st['ram_total']
            r['ram'] = 100.0 * st['ram_used'] / st['ram_total']
        g = select_gpu(st['gpus'], prefer_gpu)
        if g:
            r['gpu_info'] = g
            r['gpu'] = 100.0 * g['used'] / g['total']
        return r


def tooltip(snap):
    gb = lambda b: '%.1f' % (b / 1073741824)
    lines = []
    if snap['cpu'] is not None:
        lines.append('CPU  %d%%' % round(snap['cpu']))
    if snap['ram'] is not None:
        lines.append('RAM  %s / %s GB' % (gb(snap['ram_used']), gb(snap['ram_total'])))
    for g in snap['gpus']:
        line = '%s  %s / %s GB' % (g['name'], gb(g['used']), gb(g['total']))
        if g.get('util') is not None:
            line += '  (%d%%)' % round(g['util'])
        lines.append(line)
    return '\n'.join(lines)
