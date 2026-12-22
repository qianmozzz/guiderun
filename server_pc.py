#!/usr/bin/env python3
"""GuideRun PC (Windows / macOS / Linux).

Same Bilibili bridge and web UI as the phone build. The automatic-resume
watcher reads the computer screen through mss (or Pillow ImageGrab as a
fallback) and OCRs it with Tesseract, so no phone or ADB is involved.

Run:
    python server_pc.py [--port 8765] [--monitor 1] [--no-browser]
    python server_pc.py --monitors
"""
import argparse
import configparser
import io
import os
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from urllib.request import urlopen

import server

try:
    from PIL import Image, ImageOps, ImageGrab
except Exception:  # the UI and Bilibili bridge still work
    Image = ImageOps = ImageGrab = None

APP_DIR = Path(__file__).resolve().parent
TESSDATA_DIR = APP_DIR / 'tessdata'
_TESSDATA_COPY = None
_CONFIG = configparser.ConfigParser()


def _load_config():
    path = APP_DIR / 'config.ini'
    try:
        if path.is_file():
            _CONFIG.read(path, encoding='utf-8-sig')
    except Exception:
        pass


_load_config()


def _cfg(section, key, default=''):
    try:
        return _CONFIG.get(section, key, fallback=default).strip()
    except Exception:
        return default


def _tess_candidates():
    out = []
    env = os.environ.get('TESSERACT_CMD', '').strip().strip('"')
    if env:
        out.append(env)
    cfg = _cfg('watch', 'tesseract', '')
    if cfg:
        out.append(cfg)
    which = shutil.which('tesseract')
    if which:
        out.append(which)
    # 便携运行时：把 tesseract 解压到程序目录下的 tesseract\ 就能免安装
    out.append(str(APP_DIR / 'tesseract' / 'tesseract.exe'))
    out.append(str(APP_DIR / 'tesseract' / 'bin' / 'tesseract.exe'))
    if os.name == 'nt':
        roots = [os.environ.get('PROGRAMFILES'), os.environ.get('PROGRAMFILES(X86)'),
                 os.environ.get('LOCALAPPDATA')]
        for base in roots:
            if not base:
                continue
            for rel in ('Tesseract-OCR', r'Programs\Tesseract-OCR'):
                out.append(str(Path(base) / rel / 'tesseract.exe'))
    else:
        out.extend(['/opt/homebrew/bin/tesseract', '/usr/local/bin/tesseract',
                    '/usr/bin/tesseract'])
    return out


def find_tesseract():
    for c in _tess_candidates():
        c = os.path.expanduser(c)
        if not c:
            continue
        if os.path.isfile(c):
            return c
        if not os.path.isabs(c):
            w = shutil.which(c)
            if w:
                return w
    return ''


TESSERACT = find_tesseract()


def _monitor_index():
    raw = os.environ.get('GUIRUN_WATCH_MONITOR')
    if raw is None:
        raw = _cfg('watch', 'monitor', '1')
    try:
        return int(str(raw).strip())
    except Exception:
        return 1


def _ascii_tessdata():
    """Tesseract on Windows can choke on non-ASCII data paths; keep an ASCII copy."""
    global _TESSDATA_COPY
    src = TESSDATA_DIR / 'chi_sim.traineddata'
    if os.name != 'nt' or str(TESSDATA_DIR).isascii():
        return TESSDATA_DIR
    if _TESSDATA_COPY and (_TESSDATA_COPY / 'chi_sim.traineddata').is_file():
        return _TESSDATA_COPY
    base = Path(os.environ.get('PUBLIC', r'C:\Users\Public')) / 'guiderun-pc' / 'tessdata'
    try:
        base.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, base / 'chi_sim.traineddata')
        _TESSDATA_COPY = base
        return base
    except Exception:
        return TESSDATA_DIR


def _grab_with_mss():
    import mss
    import mss.tools
    idx = _monitor_index()
    with mss.mss() as sct:
        monitors = sct.monitors
        if idx == 0:
            mon = monitors[0]
        elif 1 <= idx < len(monitors):
            mon = monitors[idx]
        else:
            raise RuntimeError('显示器编号无效：%d（当前共 %d 项，0=全部）' % (idx, len(monitors)))
        shot = sct.grab(mon)
        return mss.tools.to_png(shot.rgb, shot.size)


def _grab_with_pillow():
    if ImageGrab is None:
        raise RuntimeError('Pillow 不可用')
    idx = _monitor_index()
    if idx > 1:
        raise RuntimeError('没有 mss 时只能采集主屏，不能采集第 %d 块屏' % idx)
    kwargs = {}
    if idx == 0 and sys.platform.startswith('win'):
        kwargs['all_screens'] = True
    im = ImageGrab.grab(**kwargs)
    buf = io.BytesIO()
    im.save(buf, format='PNG')
    return buf.getvalue()


def capture_png(serial=None):
    errs = []
    try:
        return _grab_with_mss()
    except Exception as e:
        errs.append('mss: ' + str(e))
    try:
        return _grab_with_pillow()
    except Exception as e:
        errs.append('Pillow: ' + str(e))
    raise RuntimeError('屏幕采集失败（%s）' % '；'.join(errs))


def ocr_text(png_bytes):
    if Image is None:
        raise RuntimeError('缺少 Pillow（PIL）图像库')
    if not TESSERACT:
        raise RuntimeError('找不到 Tesseract OCR（请安装 5.x，或设置 TESSERACT_CMD / config.ini）')
    td = TESSDATA_DIR / 'chi_sim.traineddata'
    if not td.is_file():
        raise RuntimeError('缺少 tessdata/chi_sim.traineddata（压缩包可能不完整）')
    im = Image.open(io.BytesIO(png_bytes)).convert('L')
    im = ImageOps.autocontrast(im)
    max_dim = int(getattr(server, 'WATCH_MAX_DIM', 1280) or 1280)
    if max(im.size) > max_dim:
        im.thumbnail((max_dim, max_dim))
    buf = io.BytesIO()
    im.save(buf, format='PNG')
    env = dict(os.environ)
    env['OMP_THREAD_LIMIT'] = '2'
    cmd = [TESSERACT, 'stdin', 'stdout', '--tessdata-dir', str(_ascii_tessdata()),
           '-l', 'chi_sim', '--psm', '6']
    try:
        r = subprocess.run(cmd, input=buf.getvalue(), capture_output=True,
                           timeout=20, env=env)
    except subprocess.TimeoutExpired:
        raise RuntimeError('OCR 超时')
    except FileNotFoundError:
        raise RuntimeError('找不到 Tesseract OCR')
    if r.returncode != 0:
        err = (r.stderr or b'').decode('utf-8', 'replace').strip()[:160]
        raise RuntimeError('OCR 失败' + (('：' + err) if err else ''))
    return (r.stdout or b'').decode('utf-8', 'replace')


def watch_runtime(force=False):
    if Image is None:
        return {'available': False, 'reason': '缺少 Pillow（PIL）图像库', 'serial': 'screen'}
    if not TESSERACT:
        return {'available': False, 'reason': '找不到 Tesseract OCR（Windows 安装 Tesseract 5 后重试）', 'serial': 'screen'}
    if not (TESSDATA_DIR / 'chi_sim.traineddata').is_file():
        return {'available': False, 'reason': '缺少 tessdata/chi_sim.traineddata', 'serial': 'screen'}
    if not force:
        try:
            capture_png()
        except Exception as e:
            return {'available': False, 'reason': str(e), 'serial': 'screen'}
    return {'available': True, 'reason': '', 'serial': 'screen'}


# The phone server's watcher loop reads these three module globals at runtime.
server._watch_runtime = watch_runtime
server._adb_screenshot = capture_png
server._ocr_text = ocr_text


def print_monitors():
    try:
        import mss
        with mss.mss() as sct:
            for i, m in enumerate(sct.monitors):
                label = '全部屏幕' if i == 0 else ('主屏' if i == 1 else '第 %d 块屏' % i)
                print('%d: %s %dx%d at (%d,%d)' % (
                    i, label, m.get('width', 0), m.get('height', 0),
                    m.get('left', 0), m.get('top', 0)))
    except Exception as e:
        print('列出显示器失败:', e)
        print('仍可在 config.ini 的 [watch] monitor 里填数字：1=主屏，2=第二块，0=全部。')


def _open_when_ready(port):
    url = 'http://127.0.0.1:%d/api/health' % port
    deadline = time.time() + 12
    while time.time() < deadline:
        try:
            with urlopen(url, timeout=0.5) as r:
                if r.status == 200:
                    break
        except Exception:
            time.sleep(0.2)
    try:
        webbrowser.open('http://127.0.0.1:%d/' % port)
    except Exception:
        pass


def main(argv=None):
    ap = argparse.ArgumentParser(description='GuideRun PC')
    ap.add_argument('--port', type=int, default=8765)
    ap.add_argument('--monitor', type=int, default=None,
                    help='mss 屏幕编号：0=全部，1=主屏，2=第二块屏')
    ap.add_argument('--monitors', action='store_true', help='列出可选屏幕后退出')
    ap.add_argument('--no-browser', action='store_true', help='不自动打开浏览器')
    args = ap.parse_args(argv)

    if args.monitors:
        print_monitors()
        return 0
    if args.port < 1 or args.port > 65535:
        print('端口无效:', args.port)
        return 2
    if args.monitor is not None:
        os.environ['GUIRUN_WATCH_MONITOR'] = str(args.monitor)

    print('GuideRun PC: http://127.0.0.1:%d/' % args.port)
    if TESSERACT:
        print('OCR:', TESSERACT)
    else:
        print('Warning: Tesseract OCR not found. The auto-resume screen detection is disabled.')
    if not (TESSDATA_DIR / 'chi_sim.traineddata').is_file():
        print('Warning: tessdata/chi_sim.traineddata is missing.')
    print('Screen capture monitor:', _monitor_index())
    # 已有跟跑助手在监听同一端口：不再起第二个（Windows 下 SO_REUSEADDR 允许多重绑定），直接开页面
    try:
        with urlopen('http://127.0.0.1:%d/api/health' % args.port, timeout=0.8) as r:
            body = r.read().decode('utf-8', 'ignore')
        if 'guiderun' in body:
            print('跟跑助手已经在运行：http://127.0.0.1:%d/' % args.port)
            if not args.no_browser:
                webbrowser.open('http://127.0.0.1:%d/' % args.port)
            return 0
    except Exception:
        pass
    if not args.no_browser:
        threading.Thread(target=_open_when_ready, args=(args.port,), daemon=True).start()
    try:
        httpd = server.Server((server.HOST, args.port), server.Handler)
    except OSError as e:
        # 端口已被占用：如果上面跑的就是跟跑助手，直接把页面打开即可
        try:
            with urlopen('http://127.0.0.1:%d/api/health' % args.port, timeout=2) as r:
                body = r.read().decode('utf-8', 'ignore')
            if 'guiderun' in body:
                print('跟跑助手已经在运行：http://127.0.0.1:%d/' % args.port)
                if not args.no_browser:
                    webbrowser.open('http://127.0.0.1:%d/' % args.port)
                return 0
        except Exception:
            pass
        print('无法监听端口 %d：%s' % (args.port, e))
        print('可能已经有一个跟跑助手在运行，换一个端口：run.bat --port 8766')
        return 1
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
