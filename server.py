#!/usr/bin/env python3
"""GuideRun local server.

Serves the static PWA and a small Bilibili bridge:
  /api/search      search UP owners or videos
  /api/up          UP owner's submitted videos (WBI + browser fingerprint)
  /api/seasons     UP owner's collections and series
  /api/collection  items in one collection (season) or series
  /api/video       video metadata + pages + collection
  /api/nodes       auto chest nodes from description + danmaku + subtitles
  /api/play        same-origin MP4 stream proxy with Range support
  /api/watch/*     local ADB screenshot + OCR collection detector

Everything runs on the local machine. No upload of user data.
"""
import os
import re
import sys
import json
import time
import math
import html as htmlmod
import hashlib
import hmac
import threading
import traceback
import urllib.parse
import subprocess
import shutil
import tempfile
import base64
import io
import uuid
import glob

import requests
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

try:
    from PIL import Image, ImageOps
except Exception:  # watch features report unavailable, the rest still works
    Image = None
    ImageOps = None

ROOT = os.path.dirname(os.path.abspath(__file__))
HOST = os.environ.get('HOST', '127.0.0.1')
PORT = int(os.environ.get('PORT', '8765'))
APP_VERSION = '1.2.5'

UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36')
BASE_HEADERS = {
    'User-Agent': UA,
    'Referer': 'https://www.bilibili.com/',
    'Origin': 'https://www.bilibili.com',
    'Accept': 'application/json, text/plain, */*',
    'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
}
VIDEO_HEADERS = {
    'User-Agent': UA,
    'Referer': 'https://www.bilibili.com/',
    'Accept': '*/*',
    'Accept-Encoding': 'identity',
}
API = 'https://api.bilibili.com'
SPI_URL = API + '/x/frontend/finger/spi'
NAV_URL = API + '/x/web-interface/nav'
SEARCH_URL = API + '/x/web-interface/search/type'
VIEW_URL = API + '/x/web-interface/view'
SPACE_URL = API + '/x/space/wbi/arc/search'
SEASONS_URL = API + '/x/polymer/web-space/seasons_series_list'
SEASON_ARCHIVES_URL = API + '/x/polymer/web-space/seasons_archives_list'
SERIES_ARCHIVES_URL = API + '/x/series/archives'
PLAYURL_URL = API + '/x/player/playurl'
PLAYER_V2_URL = API + '/x/player/v2'
DM_XML_URL = API + '/x/v1/dm/list.so'
DM_XML_ALT = 'https://comment.bilibili.com/{cid}.xml'
TICKET_URL = API + '/bapis/bilibili.api.ticket.v1.Ticket/GenWebTicket'

WBI_TAB = [46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35,
           27, 43, 5, 49, 33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13,
           37, 48, 7, 16, 24, 55, 40, 61, 26, 17, 0, 1, 60, 51, 30, 4,
           22, 25, 54, 21, 56, 59, 6, 63, 57, 62, 11, 36, 20, 34, 44, 52]

CHEST_RE = re.compile(r'宝箱|箱子|开箱|藏宝|地灵龛|灵龛')
DM_NEG_RE = re.compile(r'没有宝箱|没宝箱|没找到|找不到|哪有宝箱|宝箱在哪|为什么|为啥|怎么没|假的|不是宝箱|[?？]')
# 弹幕精度过滤：只留“点位播报”型弹幕，闲聊/情绪/第一人称一律丢弃
DM_QUESTION_RE = re.compile(r'[?？]|为什么|为啥|怎么|哪有|在哪|有没有|吗|呢')
DM_CHATTER_RE = re.compile(r'我|你|他|她|俺|咱|萌新|新手|老手|级|终于|居然|竟然|希望|惭愧|感谢|谢谢|哈哈|笑死|卧槽|哇|好家伙|大佬|前来|打卡|补漏|收藏|三连|投币|点赞|加油|支持|爱了|哭了|泪目|震惊|新手村')
DM_PLACE_RE = re.compile(r'这里|这儿|这有|这藏|左边|右边|左侧|右侧|上面|下面|底下|楼上|楼下|旁边|角落|屋顶|水下|水里|树下|墙边|洞口|山顶|传送点|坐标|石堆|石头|机关|解谜|挑战|正前方|前方|后方|门口|屋内')
DM_ACTION_RE = re.compile(r'打开|开启|开了|拿到|捡起|捡|挖出|挖|击败|打完|解锁|触发')
CONF_MIN = 0.6
COMMENT_URL = API + '/x/v2/reply/main'
# 字幕里的“废话句”：拿完之后 / 开场白 / 片尾总结，不出节点
SUB_NOISE_RE = re.compile(r'拿完|开完|开启完|拾取完|收完|完之后|正式开始|全收集|大家好|欢迎|本期|这期|这一片的宝箱')
TIMESTAMP_RE = re.compile(r'(?<!\d)(?:(\d{1,2}):)?(\d{1,2}):(\d{2})(?!\d)')
TAG_RE = re.compile(r'<[^>]+>')

# Browser fingerprint values for Bilibili's space API.
DM_IMG_LIST = '[]'
DM_IMG_STR = 'V2ViR0wgMS4wIChPcGVuR0wgRVMgMi4wIENocm9tZSkgQ2hyb21lLTEyMC4wLjAuMCBTYWZhcmkvNTM3LjM2'
DM_COVER_IMG_STR = ('QU5HTEUgKEludGVsLCBJbnRlbChSKSBVSEQgR3JhcGhpY3MgNjMwICgweDAwMDA5QkE4KSBEaXJlY3QzRDExIHZzXzVfMCBwc181XzAsIEQzRDExKUdvb2dsZSBJbmMuIChJbnRlbCEmcXVvdDs')
DM_IMG_INTER = '{"ds":[],"wh":[0,0,0],"of":[0,0,0]}'

STATIC_FILES = {
    '/': ('index.html', 'text/html; charset=utf-8', False),
    '/index.html': ('index.html', 'text/html; charset=utf-8', False),
    '/manifest.json': ('manifest.json', 'application/json; charset=utf-8', False),
    '/sw.js': ('sw.js', 'text/javascript; charset=utf-8', False),
    '/icon-192.png': ('icon-192.png', 'image/png', True),
    '/icon-512.png': ('icon-512.png', 'image/png', True),
    '/README.md': ('README.md', 'text/markdown; charset=utf-8', False),
}


# ---------------------------------------------------------------- cache

_cache = {}
_cache_lock = threading.Lock()


def cache_get(key):
    now = time.time()
    with _cache_lock:
        item = _cache.get(key)
        if item and item[0] > now:
            return item[1]
        if item:
            _cache.pop(key, None)
    return None


def cache_set(key, value, ttl):
    with _cache_lock:
        _cache[key] = (time.time() + ttl, value)


class BiliError(Exception):
    def __init__(self, code, message):
        self.code = code
        self.message = message
        super().__init__(message)


# ---------------------------------------------------------------- identity / WBI

_ident_lock = threading.Lock()
_ident = {'buvid3': '', 'buvid4': '', 'b_nut': 0, 'ticket': '', 'ticket_exp': 0, 'ts': 0}
_wbi_lock = threading.Lock()
_wbi = {'key': '', 'ts': 0}
_space_lock = threading.Lock()
_space_last = [0.0]


def ensure_identity():
    with _ident_lock:
        now = time.time()
        if _ident['buvid3'] and now - _ident['ts'] < 6 * 3600:
            return dict(_ident)
        try:
            r = requests.get(SPI_URL, headers=BASE_HEADERS, timeout=15)
            j = r.json()
            d = j.get('data') or {}
            if d.get('b_3'):
                _ident['buvid3'] = d.get('b_3')
            if d.get('b_4'):
                _ident['buvid4'] = d.get('b_4')
            _ident['b_nut'] = int(now)
            _ident['ts'] = now
        except Exception:
            pass
        # Generate a bili_ticket; failures are non-fatal.
        if not _ident['ticket'] or now >= _ident['ticket_exp'] - 300:
            try:
                ts = int(now)
                hexsign = hmac.new(b'XgwSnGZ1p', ('ts%d' % ts).encode(), hashlib.sha256).hexdigest()
                r = requests.post(
                    TICKET_URL,
                    params={'key_id': 'ec02', 'hexsign': hexsign, 'context[ts]': ts, 'csrf': ''},
                    headers=BASE_HEADERS, timeout=15)
                j = r.json()
                d = j.get('data') or {}
                if d.get('ticket'):
                    _ident['ticket'] = d.get('ticket')
                    _ident['ticket_exp'] = int(now) + int(d.get('ttl') or 0)
            except Exception:
                pass
        return dict(_ident)


_cookie_cache = {'ts': 0.0, 'sessdata': ''}


def _cfg_value(section, key):
    try:
        import configparser
        cfg = configparser.ConfigParser(interpolation=None)
        cfg.read(os.path.join(ROOT, 'config.ini'), encoding='utf-8-sig')
        return (cfg.get(section, key, fallback='', raw=True) or '').strip().strip('"')
    except Exception:
        return ''


def _set_cfg_value(section, key, value):
    """把 config.ini 里 [section] 的 key 改成 value（保留注释与其它行）。"""
    path = os.path.join(ROOT, 'config.ini')
    value = str(value or '').replace('\r', ' ').replace('\n', ' ').strip()
    lines = []
    try:
        with open(path, 'r', encoding='utf-8-sig') as f:
            lines = f.read().splitlines()
    except Exception:
        lines = []
    cur = ''
    done = False
    out = []
    for line in lines:
        s = line.strip()
        if s.startswith('[') and s.endswith(']'):
            if cur == section and not done:
                out.append('%s = %s' % (key, value))
                done = True
            cur = s[1:-1].strip()
            out.append(line)
            continue
        if cur == section and not done and not s.startswith('#') and not s.startswith(';'):
            if re.match(r'^\s*' + re.escape(key) + r'\s*=', line):
                out.append('%s = %s' % (key, value))
                done = True
                continue
        out.append(line)
    if not done:
        has = any(x.strip() == '[%s]' % section for x in out)
        if not has:
            out.append('')
            out.append('[%s]' % section)
        out.append('%s = %s' % (key, value))
    try:
        with open(path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(out) + '\n')
        return True
    except Exception:
        return False


_LOGIN = {'platform': '', 'state': 'idle', 'message': '', 'proc': None, 'profile': '',
          'port': 0, 'deadline': 0, 'stop': False}
_LOGIN_LOCK = threading.Lock()


def _edge_exe():
    env = (os.environ.get('GUIRUN_BROWSER') or '').strip().strip('"')
    if env and os.path.isfile(env):
        return env
    cfg = _cfg_value('browser', 'exe')
    if cfg and os.path.isfile(cfg):
        return cfg
    for p in (r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
              r'C:\Program Files\Microsoft\Edge\Application\msedge.exe',
              '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge'):
        if os.path.isfile(p):
            return p
    for name in ('msedge', 'microsoft-edge', 'chromium', 'chromium-browser',
                 'google-chrome', 'google-chrome-stable', 'chrome'):
        w = shutil.which(name)
        if w:
            return w
    # 手机/无 Edge 的 Linux：找系统 Chromium 或 Playwright 自带的 Chromium
    for pat in ('/usr/bin/chromium*', '/snap/bin/chromium',
                '/opt/google/chrome/chrome',
                '/data/data/com.termux/files/usr/bin/chromium',
                os.path.expanduser('~/.cache/ms-playwright/chromium-*/chrome-linux*/chrome')):
        hits = sorted(glob.glob(pat))
        for h in hits:
            if os.path.isfile(h):
                return h
    return ''


def _free_port():
    import socket
    s = socket.socket()
    try:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]
    finally:
        s.close()


def _cdp_cookies(port):
    """通过 CDP（websocket-client）读取浏览器里的 cookie。"""
    try:
        import websocket
    except Exception:
        return []
    ws_url = ''
    try:
        r = requests.get('http://127.0.0.1:%d/json' % port, timeout=2)
        for t in r.json():
            if t.get('type') == 'page' and t.get('webSocketDebuggerUrl'):
                ws_url = t['webSocketDebuggerUrl']
                break
    except Exception:
        return []
    if not ws_url:
        return []
    ws = None
    try:
        ws = websocket.create_connection(ws_url, timeout=5, suppress_origin=True)
        ws.send(json.dumps({'id': 1, 'method': 'Network.enable'}))
        ws.recv()
        ws.send(json.dumps({'id': 2, 'method': 'Network.getAllCookies'}))
        for _ in range(8):
            m = json.loads(ws.recv())
            if m.get('id') == 2:
                return (m.get('result') or {}).get('cookies') or []
    except Exception:
        return []
    finally:
        try:
            if ws:
                ws.close()
        except Exception:
            pass
    return []


def _login_platform_spec(name):
    if name == 'douyin':
        return {'url': 'https://www.douyin.com/', 'section': 'douyin', 'key': 'cookie',
                'match': lambda c: 'douyin' in (c.get('domain') or '')}
    if name == 'bilibili':
        return {'url': 'https://passport.bilibili.com/login', 'section': 'bili', 'key': 'sessdata',
                'match': lambda c: 'bilibili' in (c.get('domain') or '')}
    return None


def _login_cleanup():
    proc = _LOGIN.get('proc')
    try:
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except Exception:
                proc.kill()
    except Exception:
        pass
    prof = _LOGIN.get('profile')
    if prof:
        shutil.rmtree(prof, ignore_errors=True)
    with _LOGIN_LOCK:
        _LOGIN.update(proc=None, profile='')


def _login_worker(name):
    spec = _login_platform_spec(name)
    if not spec:
        return
    port = _LOGIN.get('port') or 0
    try:
        while time.time() < _LOGIN.get('deadline', 0) and not _LOGIN.get('stop'):
            cookies = [c for c in _cdp_cookies(port) if spec['match'](c)]
            if name == 'douyin':
                ok = any((c.get('name') or '') in ('sessionid', 'sessionid_ss') and (c.get('value') or '')
                         for c in cookies)
                if ok:
                    val = '; '.join('%s=%s' % (c.get('name'), c.get('value')) for c in cookies)
                    if _set_cfg_value(spec['section'], spec['key'], val):
                        with _LOGIN_LOCK:
                            _LOGIN.update(state='ok', message='登录成功，已保存抖音 Cookie')
                    else:
                        with _LOGIN_LOCK:
                            _LOGIN.update(state='error', message='写 config.ini 失败')
                    break
            elif name == 'bilibili':
                sess = ''
                for c in cookies:
                    if (c.get('name') or '') == 'SESSDATA' and (c.get('value') or ''):
                        sess = c['value']
                        break
                if sess:
                    if _set_cfg_value(spec['section'], spec['key'], sess):
                        with _LOGIN_LOCK:
                            _LOGIN.update(state='ok', message='登录成功，已保存 B 站 SESSDATA')
                    else:
                        with _LOGIN_LOCK:
                            _LOGIN.update(state='error', message='写 config.ini 失败')
                    break
            time.sleep(2)
        else:
            with _LOGIN_LOCK:
                if _LOGIN.get('state') == 'running':
                    _LOGIN.update(state='timeout', message='等待登录超时（5 分钟）')
    finally:
        _login_cleanup()


def api_login_start(body):
    name = str((body or {}).get('platform') or '').strip().lower()
    spec = _login_platform_spec(name)
    if not spec:
        raise BiliError('bad_request', '未知平台')
    edge = _edge_exe()
    if not edge:
        raise BiliError('no_edge', '找不到 Edge（需要 Edge 来弹登录窗口）')
    with _LOGIN_LOCK:
        if _LOGIN.get('state') == 'running':
            _LOGIN['stop'] = True
    time.sleep(0.3)
    port = _free_port()
    prof = tempfile.mkdtemp(prefix='guiderun-login-')
    args = [edge, '--remote-debugging-port=%d' % port, '--user-data-dir=' + prof,
            '--no-first-run', '--no-default-browser-check', '--remote-allow-origins=*',
            '--new-window', spec['url']]
    if os.name != 'nt':
        args += ['--no-sandbox', '--disable-dev-shm-usage']
    try:
        proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        shutil.rmtree(prof, ignore_errors=True)
        raise BiliError('no_edge', '启动 Edge 失败：' + str(e)[:80])
    with _LOGIN_LOCK:
        _LOGIN.update(platform=name, state='running', message='已打开登录窗口，请在窗口里完成登录…',
                      proc=proc, profile=prof, port=port, deadline=time.time() + 300, stop=False)
    threading.Thread(target=_login_worker, args=(name,), daemon=True).start()
    return {'platform': name, 'state': 'running', 'message': _LOGIN['message']}


_login_check_cache = {'t': 0.0, 'data': None}


def api_login_check(force=False):
    """检查 B 站 / 抖音登录态（默认 60 秒缓存，force=True 强制刷新）。"""
    now = time.time()
    if not force and _login_check_cache['data'] and now - _login_check_cache['t'] < 60:
        cached = dict(_login_check_cache['data'])
        cached['cached'] = True
        cached['ageSec'] = int(now - _login_check_cache['t'])
        return cached
    out = {'bilibili': {'configured': False, 'loggedIn': False, 'name': '', 'message': ''},
           'douyin': {'configured': False, 'loggedIn': False, 'message': ''}}
    # B 站：有 SESSDATA 就调 nav 看 isLogin
    sess = _bili_sessdata()
    out['bilibili']['configured'] = bool(sess)
    if sess:
        try:
            s = make_session()
            nav = s.get(NAV_URL, timeout=8).json()
            d = nav.get('data') or {}
            out['bilibili']['loggedIn'] = bool(d.get('isLogin'))
            out['bilibili']['name'] = d.get('uname') or ''
            if not d.get('isLogin'):
                out['bilibili']['message'] = 'SESSDATA 已过期'
        except Exception:
            out['bilibili']['message'] = '检查 B 站登录态失败'
    # 抖音：有 cookie 就用搜索接口探一下（成功=登录有效；2483=未登录/过期）
    ck = (os.environ.get('DOUYIN_COOKIE') or '').strip() or _cfg_value('douyin', 'cookie')
    out['douyin']['configured'] = bool(ck)
    if ck:
        try:
            r = api_douyin_search('抖音', 0)
            if r.get('items'):
                out['douyin']['loggedIn'] = True
            else:
                out['douyin']['message'] = '搜索返回空（可能被风控要验证）'
        except BiliError as e:
            if e.code in ('dy_2483', 'dy_verify'):
                out['douyin']['message'] = '登录态在，但抖音要求人机验证（菜单「抖音验证」过一次）'
            else:
                out['douyin']['message'] = e.message
        except Exception:
            out['douyin']['message'] = '检查抖音登录态失败'
    data = {'ok': True, **out}
    _login_check_cache.update(t=now, data=data)
    fresh = dict(data)
    fresh['cached'] = False
    fresh['checkedAt'] = int(now)
    return fresh


def api_login_status(name):
    with _LOGIN_LOCK:
        if name and _LOGIN.get('platform') and name != _LOGIN.get('platform'):
            return {'state': 'idle', 'message': ''}
        return {'state': _LOGIN.get('state') or 'idle', 'message': _LOGIN.get('message') or ''}


def api_login_cancel(body):
    name = str((body or {}).get('platform') or '').strip().lower()
    with _LOGIN_LOCK:
        if name and name != _LOGIN.get('platform'):
            return {'state': 'idle'}
        _LOGIN['stop'] = True
        if _LOGIN.get('state') == 'running':
            _LOGIN['state'] = 'stopped'
    _login_cleanup()
    return {'state': 'stopped'}


def _ver_tuple(v):
    return tuple(int(x) for x in re.findall(r'\d+', str(v or '0'))[:4])


def _ver_gt(a, b):
    x, y = _ver_tuple(a), _ver_tuple(b)
    n = max(len(x), len(y))
    x = x + (0,) * (n - len(x))
    y = y + (0,) * (n - len(y))
    return x > y


def api_update_check():
    """检查更新：从 config.ini [update] url（或环境变量 GUIRUN_UPDATE_URL）拉 update.json。
    支持纯 JSON，也支持时讯雷达那种 window.__GUIRUN_UPDATE({...}) 的 JS 包裹。"""
    url = (os.environ.get('GUIRUN_UPDATE_URL') or '').strip().strip('"') or _cfg_value('update', 'url')
    base = {'configured': bool(url), 'current': APP_VERSION, 'hasUpdate': False,
            'latest': '', 'url': '', 'size': 0, 'sha256': '', 'note': ''}
    if not url:
        base['message'] = '还没有配置更新源：config.ini 的 [update] url'
        return base
    try:
        r = requests.get(url, timeout=6, headers=BASE_HEADERS,
                         params={'_': int(time.time())})
    except requests.RequestException:
        base['error'] = '连接更新源失败'
        return base
    if r.status_code != 200:
        base['error'] = '更新源返回 HTTP %d' % r.status_code
        return base
    text = r.content.decode('utf-8', 'ignore') or ''
    info = None
    try:
        info = json.loads(text)
    except Exception:
        m = re.search(r'\{[\s\S]*\}', text)
        if m:
            try:
                info = json.loads(m.group(0))
            except Exception:
                info = None
    if not isinstance(info, dict) or not info.get('version'):
        base['error'] = '更新源内容格式不对'
        return base
    latest = str(info.get('version') or '').strip()[:40]
    base.update({
        'latest': latest,
        'hasUpdate': _ver_gt(latest, APP_VERSION),
        'url': str(info.get('url') or '')[:500],
        'size': info.get('size') or 0,
        'sha256': str(info.get('sha256') or '')[:128],
        'note': str(info.get('note') or '')[:300],
    })
    return base


def api_feedback(body):
    body = body if isinstance(body, dict) else {}
    text = str(body.get('text') or '').strip()[:6000]
    if not text:
        raise BiliError('bad_request', '反馈内容为空')
    diag = body.get('diagnostics')
    rec = {'time': int(time.time()),
           'text': text,
           'diagnostics': diag if isinstance(diag, dict) else {}}
    out_dir = os.path.join(ROOT, 'logs')
    try:
        os.makedirs(out_dir, exist_ok=True)
        with open(os.path.join(out_dir, 'feedback.jsonl'), 'a', encoding='utf-8') as f:
            f.write(json.dumps(rec, ensure_ascii=False) + '\n')
    except Exception as e:
        raise BiliError('io', '写入反馈失败：' + str(e)[:80])
    return {'saved': True, 'file': 'logs/feedback.jsonl'}


def _bili_sessdata():
    """可选的 B 站登录 Cookie（config.ini [bili] sessdata 或环境变量 BILIBILI_SESSDATA）。
    填了之后字幕/AI 总结/章节接口才会放行，节点来源更准。"""
    now = time.time()
    if now - _cookie_cache['ts'] < 60:
        return _cookie_cache['sessdata']
    val = (os.environ.get('BILIBILI_SESSDATA') or '').strip().strip('"')
    if not val:
        try:
            import configparser
            cfg = configparser.ConfigParser(interpolation=None)
            cfg.read(os.path.join(ROOT, 'config.ini'), encoding='utf-8-sig')
            val = (cfg.get('bili', 'sessdata', fallback='', raw=True) or '').strip().strip('"')
        except Exception:
            val = ''
    _cookie_cache.update(ts=now, sessdata=val)
    return val


def make_session():
    ident = ensure_identity()
    s = requests.Session()
    s.headers.update(BASE_HEADERS)
    for name, value in (('buvid3', ident.get('buvid3')), ('buvid4', ident.get('buvid4')),
                        ('b_nut', str(ident.get('b_nut') or '')), ('bili_ticket', ident.get('ticket'))):
        if value:
            s.cookies.set(name, value, domain='.bilibili.com')
    sessdata = _bili_sessdata()
    if sessdata:
        s.cookies.set('SESSDATA', sessdata, domain='.bilibili.com')
    return s


def wbi_key():
    with _wbi_lock:
        if _wbi['key'] and time.time() - _wbi['ts'] < 6 * 3600:
            return _wbi['key']
        s = make_session()
        r = s.get(NAV_URL, timeout=15)
        j = r.json()
        d = j.get('data') or {}
        w = d.get('wbi_img') or {}
        img = w.get('img_url', '').rsplit('/', 1)[-1].split('.')[0]
        sub = w.get('sub_url', '').rsplit('/', 1)[-1].split('.')[0]
        raw = img + sub
        if len(raw) < 64:
            raise BiliError('wbi', '无法从 B 站获取 WBI 密钥')
        key = ''.join(raw[i] for i in WBI_TAB)[:32]
        _wbi['key'] = key
        _wbi['ts'] = time.time()
        return key


def wbi_sign(params):
    key = wbi_key()
    p = {k: v for k, v in params.items() if v is not None}
    p['wts'] = int(time.time())
    filtered = {}
    for k, v in p.items():
        filtered[k] = ''.join(ch for ch in str(v) if ch not in "!'()*")
    query = urllib.parse.urlencode(dict(sorted(filtered.items())))
    filtered = dict(sorted(filtered.items()))
    filtered['w_rid'] = hashlib.md5((query + key).encode()).hexdigest()
    return filtered


def bili_json(session, url, params=None, headers=None, timeout=20, signed=False):
    if signed:
        params = wbi_sign(params or {})
    try:
        r = session.get(url, params=params, headers=headers or {}, timeout=timeout)
    except requests.RequestException:
        raise BiliError('network', '连接 B 站失败，请检查网络')
    if r.status_code in (412, 429):
        raise BiliError('risk', 'B 站风控拦截（HTTP %d），请稍后重试' % r.status_code)
    if r.status_code != 200:
        raise BiliError('http', 'B 站接口返回 HTTP %d' % r.status_code)
    try:
        j = r.json()
    except ValueError:
        raise BiliError('json', 'B 站返回了非 JSON 数据')
    code = j.get('code', 0)
    if code != 0:
        msg = j.get('message') or 'B 站接口错误'
        if code in (-352, -799, -412):
            raise BiliError('risk', 'B 站风控/限流：%s（可稍后再试）' % msg)
        raise BiliError(str(code), msg)
    return j.get('data') or {}


# ---------------------------------------------------------------- mapping helpers

def strip_html(text):
    if text is None:
        return ''
    return htmlmod.unescape(TAG_RE.sub('', str(text))).strip()


def norm_img(url):
    if not url:
        return ''
    url = str(url).strip()
    if url.startswith('//'):
        return 'https:' + url
    if url.startswith('http://'):
        return 'https://' + url[len('http://'):]
    return url


def parse_length(value):
    if value is None:
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    s = str(value).strip()
    if not s:
        return 0
    if ':' in s:
        parts = [p for p in s.split(':') if p != '']
        try:
            nums = [int(float(p)) for p in parts]
        except ValueError:
            return 0
        if len(nums) == 2:
            return nums[0] * 60 + nums[1]
        if len(nums) == 3:
            return nums[0] * 3600 + nums[1] * 60 + nums[2]
        return 0
    try:
        return int(float(s))
    except ValueError:
        return 0


def map_search_user(u):
    return {
        'mid': u.get('mid'),
        'name': strip_html(u.get('uname')),
        'face': norm_img(u.get('upic')),
        'fans': u.get('fans') or 0,
        'videos': u.get('videos') or 0,
        'sign': strip_html(u.get('usign') or u.get('sign') or ''),
    }


def map_video_item(v, space=False):
    if space:
        return {
            'bvid': v.get('bvid'),
            'aid': v.get('aid'),
            'title': strip_html(v.get('title')),
            'cover': norm_img(v.get('pic')),
            'description': strip_html(v.get('description') or ''),
            'author': strip_html(v.get('author') or ''),
            'mid': v.get('mid'),
            'duration': parse_length(v.get('length')),
            'pubdate': v.get('created'),
            'play': v.get('play') or 0,
            'danmaku': v.get('video_review') or v.get('danmaku') or 0,
        }
    return {
        'bvid': v.get('bvid'),
        'aid': v.get('aid'),
        'title': strip_html(v.get('title')),
        'cover': norm_img(v.get('pic')),
        'description': strip_html(v.get('description') or ''),
        'author': strip_html(v.get('author') or ''),
        'mid': v.get('mid'),
        'duration': parse_length(v.get('duration')),
        'pubdate': v.get('pubdate'),
        'play': v.get('play') or 0,
        'danmaku': v.get('video_review') or v.get('danmaku') or 0,
        'tag': strip_html(v.get('tag') or ''),
    }


def map_archive(a):
    stat = a.get('stat') or {}
    return {
        'bvid': a.get('bvid'),
        'aid': a.get('aid'),
        'title': strip_html(a.get('title')),
        'cover': norm_img(a.get('pic')),
        'duration': parse_length(a.get('duration')),
        'pubdate': a.get('pubdate') or a.get('ctime'),
        'play': stat.get('view') or a.get('play') or 0,
        'danmaku': stat.get('danmaku') or 0,
    }


def map_collection(item, kind):
    meta = item.get('meta') or {}
    if kind == 'season':
        cid = meta.get('season_id')
        title = meta.get('title') or meta.get('name') or ''
    else:
        cid = meta.get('series_id')
        title = meta.get('title') or meta.get('name') or ''
    archives = [map_archive(a) for a in (item.get('archives') or [])]
    return {
        'kind': kind,
        'id': cid,
        'title': strip_html(title),
        'cover': norm_img(meta.get('cover')),
        'description': strip_html(meta.get('description') or ''),
        'total': meta.get('total') or len(archives),
        'mid': meta.get('mid'),
        'archives': archives,
    }


def map_video_detail(data):
    owner = data.get('owner') or {}
    pages = []
    for p in (data.get('pages') or []):
        pages.append({
            'page': p.get('page') or 1,
            'cid': p.get('cid'),
            'part': strip_html(p.get('part') or ''),
            'duration': parse_length(p.get('duration')),
        })
    if not pages and data.get('cid'):
        pages.append({'page': 1, 'cid': data.get('cid'), 'part': '', 'duration': parse_length(data.get('duration'))})
    season = None
    us = data.get('ugc_season') or {}
    if us:
        episodes = []
        for sec in (us.get('sections') or []):
            for ep in (sec.get('episodes') or []):
                arc = ep.get('arc') or {}
                episodes.append({
                    'bvid': ep.get('bvid') or arc.get('bvid'),
                    'aid': ep.get('aid') or arc.get('aid'),
                    'cid': ep.get('cid'),
                    'page': ep.get('page') or 1,
                    'title': strip_html(ep.get('title') or arc.get('title') or ''),
                    'duration': parse_length(arc.get('duration') or ep.get('duration')),
                    'cover': norm_img(arc.get('pic')),
                    'pubdate': arc.get('pubdate'),
                })
        if episodes:
            season = {
                'id': us.get('id'),
                'title': strip_html(us.get('title') or ''),
                'total': len(episodes),
                'episodes': episodes,
            }
    stat = data.get('stat') or {}
    return {
        'bvid': data.get('bvid'),
        'aid': data.get('aid'),
        'cid': data.get('cid'),
        'title': strip_html(data.get('title') or ''),
        'desc': strip_html(data.get('desc') or ''),
        'cover': norm_img(data.get('pic')),
        'duration': parse_length(data.get('duration')),
        'pubdate': data.get('pubdate'),
        'owner': {
            'mid': owner.get('mid'),
            'name': strip_html(owner.get('name') or ''),
            'face': norm_img(owner.get('face')),
        },
        'pages': pages,
        'season': season,
        'stat': {
            'view': stat.get('view') or 0,
            'danmaku': stat.get('danmaku') or 0,
            'like': stat.get('like') or 0,
            'coin': stat.get('coin') or 0,
            'favorite': stat.get('favorite') or 0,
            'share': stat.get('share') or 0,
        },
    }


# ---------------------------------------------------------------- Bilibili calls

GUIDE_TITLE_RE = re.compile(
    r'攻略|宝箱|神瞳|全收集|一条龙|收集|探索|任务|解谜|地图|路线|教学|速刷|速通|教程|跑图|瞳|进度|成就'
    r'|指南|测评|评测|对比|配队|阵容|机制|解析|推荐|入坑|开荒|养成|强度|手法|演示|保姆|新手|全流程'
    r'|通关|打法|思路|技巧|要点|汇总|大全|位置|坐标|获取|材料|刷取')

GUIDE_NEG_RE = re.compile(
    r'直播回放|回放|录播|杂谈|切片|整活|抽奖|广告|恰饭|代肝|接单|吐槽|乐子|水友|连麦|道歉|澄清|公告')

# 游戏别名：标题/合集名里常只写简称，判定「是否属于这个游戏」时一并认
GAME_ALIAS = {
    '原神': ['原神', '提瓦特', '至冬', '纳塔', '蒙德', '璃月', '稻妻', '须弥', '枫丹'],
    '星穹铁道': ['星穹铁道', '崩铁', '星铁', '翁星', '千星城'],
    '绝区零': ['绝区零', 'ZZZ'],
    '鸣潮': ['鸣潮'],
    '幻塔': ['幻塔'],
    '无限暖暖': ['无限暖暖', '暖暖'],
    '燕云十六声': ['燕云十六声', '燕云'],
    '逆水寒': ['逆水寒'],
    '一梦江湖': ['一梦江湖'],
    '明日之后': ['明日之后'],
    '星球重启': ['星球重启'],
    '幻兽帕鲁': ['幻兽帕鲁', 'Palworld'],
    '我的世界': ['我的世界', 'Minecraft'],
    '深海迷航': ['深海迷航', 'Subnautica'],
    '无人深空': ['无人深空'],
    '塞尔达': ['塞尔达', '王国之泪', '旷野之息'],
    '蓝色星原': ['蓝色星原'],
    '白银之城': ['白银之城'],
}


def _is_guide_title(text):
    s = str(text or '')
    if not s:
        return False
    if GUIDE_NEG_RE.search(s) and not re.search(r'全收集|一条龙|保姆|跟跑', s):
        return False
    return bool(GUIDE_TITLE_RE.search(s))


def games_in_text(text):
    """从标题/合集名里认出游戏（含别名）。"""
    s = str(text or '').lower()
    if not s:
        return []
    out = []
    for game, aliases in GAME_ALIAS.items():
        for a in aliases:
            if a.lower() in s:
                out.append(game)
                break
    return out


_GUIDE_LOCK = threading.Lock()
_GUIDE_JOBS = set()


def _guide_check_one(u):
    """检查一个 UP 的攻略投稿数。成功缓存 30 分钟；风控失败只短缓存，下次再试。"""
    mid = str(u.get('mid') or '')
    hit = cache_get(('guide', mid))
    if isinstance(hit, dict):
        return hit
    n = 0
    hitc = 0
    games = set()
    ok = False
    items = []
    try:
        r = api_up(u.get('mid'), 1, 'pubdate', u.get('name') or '', fast=True)
        items = r.get('items') or []
        ok = True
    except Exception:
        items = []
    if not items:
        # 空间接口被风控（412）时改走合集/系列聚合，这条路在手机网络下通常还通
        try:
            coll_items = up_videos_from_collections(u.get('mid'), u.get('name') or '')
            if coll_items:
                items = coll_items
                ok = True
        except Exception:
            pass
    for it in items:
        if not _is_guide_title(it.get('title')):
            continue
        n += 1
        g = games_in_text(it.get('title')) or games_in_text(it.get('collection'))
        if g:
            hitc += 1
            games.update(g)
    info = {'guideCount': n, 'gameHit': hitc, 'games': sorted(games),
            'ok': ok, 'ts': time.time()}
    cache_set(('guide', mid), info, 1800 if ok else 60)
    return info


def _guide_check_worker(jkey, items, max_check=12, deadline_s=30):
    try:
        cands = []
        for u in items:
            try:
                total = int(u.get('videos') or 0)
            except (TypeError, ValueError):
                total = 0
            if total < 5:
                continue
            cands.append((total, int(u.get('fans') or 0), u))
        cands.sort(key=lambda x: (-x[0], -x[1]))
        t0 = time.time()
        for _total, _fans, u in cands[:max_check]:
            if time.time() - t0 > deadline_s:
                break
            _guide_check_one(u)
    finally:
        with _GUIDE_LOCK:
            _GUIDE_JOBS.discard(jkey)


def _enrich_search_users(items, query, page, max_check=12):
    """UP 主搜索的「攻略号」筛选：不阻塞接口。
    命中缓存的立刻带 guideCount；未核验的交给后台线程慢慢查，
    接口先返回 B 站原始结果，前端轮询同一接口，查完自动换成筛选后的列表。
    被风控查不了的 UP 不会被丢掉，也不会让搜索结果变成空的。"""
    for u in items:
        u['platform'] = 'bilibili'
    cands = []
    for u in items:
        try:
            total = int(u.get('videos') or 0)
        except (TypeError, ValueError):
            total = 0
        if total < 5:
            u['guideCount'] = 0
            continue
        cands.append((total, int(u.get('fans') or 0), u))
    cands.sort(key=lambda x: (-x[0], -x[1]))
    check = [u for _t, _f, u in cands[:max_check]]
    if not check:
        return {'items': items, 'guidePending': False, 'guideChecked': 0, 'guideTotal': 0,
                'guideMessage': ('没有筛到攻略号，先显示全部 UP 主结果' if items else '')}
    checked = 0
    partial = False
    for u in check:
        info = cache_get(('guide', str(u.get('mid') or '')))
        if not isinstance(info, dict):
            continue
        checked += 1
        u['guideCount'] = info.get('guideCount') or 0
        u['gameHit'] = info.get('gameHit') or 0
        u['games'] = info.get('games') or []
        if not info.get('ok'):
            partial = True
    if checked < len(check):
        jkey = (query, page)
        with _GUIDE_LOCK:
            if jkey not in _GUIDE_JOBS:
                _GUIDE_JOBS.add(jkey)
                threading.Thread(target=_guide_check_worker, args=(jkey, items),
                                 daemon=True).start()
        return {'items': items, 'guidePending': True, 'guideChecked': checked,
                'guideTotal': len(check), 'guideMessage': ''}
    out = []
    for u in check:
        info = cache_get(('guide', str(u.get('mid') or ''))) or {}
        n = int(u.get('guideCount') or 0)
        hitc = int(u.get('gameHit') or 0)
        if not info.get('ok') or (n >= 5 and (hitc >= 3 or (hitc >= 1 and n >= 12))):
            out.append(u)
    out.sort(key=lambda x: (-(x.get('guideCount') or 0), -(x.get('gameHit') or 0)))
    msg = ''
    if not out:
        msg = '没有筛到攻略号，先显示全部 UP 主结果'
        out = check
    if partial:
        msg = (msg + '；' if msg else '') + '部分 UP 主投稿被 B 站风控，已保留显示'
    return {'items': out, 'guidePending': False, 'guideChecked': checked,
            'guideTotal': len(check), 'guideMessage': msg}


def api_douyin_search_user(q, page=1):
    q = str(q or '').strip()
    if not q:
        raise BiliError('bad_request', '缺少搜索词')
    s = _dy_pc_session()
    p = dict(DY_BASE_PARAMS)
    p.update({'search_channel': 'aweme_user_web', 'keyword': q, 'search_source': 'normal_search',
              'query_correct_type': '1', 'is_filter_search': '0', 'from_group_id': '',
              'offset': str((max(1, int(page or 1)) - 1) * 10), 'count': '10'})
    p = _dy_sign(p)
    try:
        r = s.get('https://www.douyin.com/aweme/v1/web/general/search/single/', params=p, timeout=20)
    except requests.RequestException:
        raise BiliError('network', '连接抖音失败')
    if r.status_code != 200:
        raise BiliError('dy_http', '抖音返回 HTTP %d（请先在菜单登录抖音）' % r.status_code)
    try:
        j = r.json()
    except Exception:
        raise BiliError('json', '抖音返回了非 JSON 数据')
    sc = j.get('status_code') or 0
    if sc != 0:
        raise BiliError('dy_%s' % sc, (j.get('status_msg') or ('抖音搜索失败(%s)' % sc)) + '；请在菜单里点抖音登录')
    items = []
    for d in (j.get('data') or []):
        ui = d.get('user_list') if isinstance(d, dict) else None
        if isinstance(ui, list):
            ui = ui[0] if ui else None
        if not isinstance(ui, dict):
            ui = d.get('user_info') if isinstance(d, dict) else None
        if not isinstance(ui, dict):
            ui = d if isinstance(d, dict) and d.get('sec_uid') else None
        if not isinstance(ui, dict):
            continue
        u = ui.get('user_info') if isinstance(ui.get('user_info'), dict) else ui
        sec = u.get('sec_uid') or ''
        if not sec:
            continue
        face = ''
        av = u.get('avatar_thumb') or u.get('avatar_medium') or {}
        if isinstance(av, dict):
            ul = av.get('url_list') or []
            if ul:
                face = str(ul[0])
        items.append({'mid': sec, 'name': str(u.get('nickname') or ''), 'face': face,
                      'fans': u.get('follower_count') or 0, 'videos': u.get('aweme_count') or 0,
                      'sign': str(u.get('signature') or ''), 'platform': 'douyin'})
    return {'type': 'user', 'items': items, 'page': max(1, int(page or 1)),
            'total': len(items), 'totalPages': 1}


def api_search(kind, query, page, platform='bilibili'):
    platform = (platform or 'bilibili').lower()
    if platform == 'douyin':
        if kind == 'user':
            return api_douyin_search_user(query, page)
        d = api_douyin_search(query, (max(1, int(page or 1)) - 1) * 10)
        return {'type': 'video', 'items': d.get('items') or [], 'page': max(1, int(page or 1)),
                'total': len(d.get('items') or []), 'totalPages': 1}
    kind = 'bili_user' if kind == 'user' else 'video'
    query = (query or '').strip()
    if not query:
        raise BiliError('bad_request', '搜索词不能为空')
    page = max(1, int(page or 1))
    if kind != 'bili_user':
        key = ('search', kind, query, page)
        hit = cache_get(key)
        if hit is not None:
            return hit
        s = make_session()
        data = bili_json(s, SEARCH_URL, {
            'search_type': kind,
            'keyword': query,
            'page': page,
            'page_size': 20,
        })
        raw = data.get('result') or []
        if isinstance(raw, dict):
            raw = raw.get('result') or []
        items = [map_video_item(v) for v in raw if isinstance(v, dict) and v.get('bvid')]
        for it in items:
            it['platform'] = 'bilibili'
        out = {
            'type': 'video',
            'items': items,
            'page': page,
            'total': data.get('numResults') or 0,
            'totalPages': data.get('numPages') or 0,
        }
        cache_set(key, out, 120)
        return out
    # UP 主搜索：原始结果先返回；攻略号核验在后台补，不阻塞请求
    rawkey = ('search_raw_user', query, page)
    raw = cache_get(rawkey)
    if raw is None:
        s = make_session()
        data = bili_json(s, SEARCH_URL, {
            'search_type': kind,
            'keyword': query,
            'page': page,
            'page_size': 20,
        })
        rl = data.get('result') or []
        if isinstance(rl, dict):
            rl = rl.get('result') or []
        raw = {
            'items': [map_search_user(u) for u in rl if isinstance(u, dict)],
            'total': data.get('numResults') or 0,
            'totalPages': data.get('numPages') or 0,
        }
        cache_set(rawkey, raw, 120)
    items = [dict(u) for u in (raw.get('items') or [])]
    out = {
        'type': 'user',
        'items': items,
        'page': page,
        'total': raw.get('total') or 0,
        'totalPages': raw.get('totalPages') or 0,
    }
    out.update(_enrich_search_users(items, query, page))
    return out


def fallback_search_up(uname, mid, page, timeout=20):
    """When the space API is risk-controlled, search videos by UP name and filter."""
    query = (uname or '').strip()
    if not query:
        return [], 0
    s = make_session()
    data = bili_json(s, SEARCH_URL, {
        'search_type': 'video',
        'keyword': query,
        'page': page,
        'page_size': 20,
        'order': 'pubdate',
    }, timeout=timeout)
    raw = data.get('result') or []
    if isinstance(raw, dict):
        raw = raw.get('result') or []
    items = []
    for v in raw:
        if not isinstance(v, dict) or not v.get('bvid'):
            continue
        try:
            if int(v.get('mid') or 0) != mid:
                continue
        except (TypeError, ValueError):
            continue
        items.append(map_video_item(v))
    return items, int(data.get('numPages') or 0)


SEASONS_URL = API + '/x/polymer/web-space/seasons_series_list'
SEASONS_ARCH_URL = API + '/x/polymer/web-space/seasons_archives_list'
SERIES_ARCH_URL = API + '/x/series/archives'


def _cache_drop(key):
    with _cache_lock:
        _cache.pop(key, None)


def _get_json(session, url, params, referer, origin='https://www.bilibili.com'):
    """普通（非 wbi）接口取 JSON，统一错误码。"""
    try:
        r = session.get(url, params=params, timeout=15,
                        headers={'Referer': referer, 'Origin': origin})
    except requests.RequestException:
        raise BiliError('network', '连接 B 站失败')
    if r.status_code == 412:
        raise BiliError('risk', 'B 站风控拦截（HTTP 412），请稍后重试')
    if r.status_code != 200:
        raise BiliError('http', 'B 站返回 HTTP %d' % r.status_code)
    try:
        j = r.json()
    except ValueError:
        raise BiliError('json', 'B 站返回了非 JSON 数据')
    code = j.get('code')
    if code not in (0, None):
        raise BiliError('bili_%s' % code, str(j.get('message') or ('B 站返回错误码 %s' % code)))
    return j


def api_up_collections(mid):
    """合集(season) / 系列(series) 列表——这条路基本不吃空间接口的风控。"""
    try:
        mid = int(mid)
    except (TypeError, ValueError):
        raise BiliError('bad_request', 'UP 主 mid 不正确')
    key = ('colls', mid)
    hit = cache_get(key)
    if hit is not None:
        return hit
    s = make_session()
    ref = 'https://space.bilibili.com/%d/video' % mid
    j = _get_json(s, SEASONS_URL, {'mid': mid, 'page_num': 1, 'page_size': 20,
                                   'web_location': '333.1387'}, ref)
    il = (j.get('data') or {}).get('items_lists') or {}
    seasons = []
    for x in (il.get('seasons_list') or []):
        meta = x.get('meta') or {}
        seasons.append({'id': meta.get('season_id'), 'name': strip_html(meta.get('name')),
                        'total': meta.get('total') or 0,
                        'cover': norm_img(meta.get('cover') or '')})
    series = []
    for x in (il.get('series_list') or []):
        meta = x.get('meta') or {}
        series.append({'id': meta.get('series_id'), 'name': strip_html(meta.get('name')),
                       'total': meta.get('total') or 0,
                       'cover': norm_img(meta.get('cover') or '')})
    out = {'mid': mid, 'seasons': [x for x in seasons if x['id']], 'series': [x for x in series if x['id']]}
    cache_set(key, out, 900)
    return out


def api_season_archives(mid, season_id, page=1, page_size=100):
    try:
        mid = int(mid)
        season_id = int(season_id)
    except (TypeError, ValueError):
        raise BiliError('bad_request', '合集参数不正确')
    page = max(1, int(page or 1))
    key = ('season', mid, season_id, page, page_size)
    hit = cache_get(key)
    if hit is not None:
        return hit
    s = make_session()
    ref = 'https://space.bilibili.com/%d/video' % mid
    j = _get_json(s, SEASONS_ARCH_URL, {'mid': mid, 'season_id': season_id,
                                        'sort_reverse': 'true', 'page_num': page,
                                        'page_size': page_size}, ref)
    d = j.get('data') or {}
    arcs = d.get('archives') or []
    meta = d.get('meta') or {}
    items = [map_archive(a) for a in arcs if isinstance(a, dict) and a.get('bvid')]
    total = meta.get('total') or len(items)
    out = {'mid': mid, 'season_id': season_id, 'items': items, 'page': page,
           'total': total, 'totalPages': int(math.ceil(total / page_size)) if total else 1,
           'name': strip_html(meta.get('name') or '')}
    cache_set(key, out, 900)
    return out


def api_series_archives(mid, series_id, page=1, page_size=30):
    try:
        mid = int(mid)
        series_id = int(series_id)
    except (TypeError, ValueError):
        raise BiliError('bad_request', '系列参数不正确')
    key = ('series', mid, series_id, page)
    hit = cache_get(key)
    if hit is not None:
        return hit
    s = make_session()
    ref = 'https://space.bilibili.com/%d/video' % mid
    j = _get_json(s, SERIES_ARCH_URL, {'mid': mid, 'series_id': series_id, 'only_normal': 'true',
                                       'sort': 'desc', 'pn': page, 'ps': page_size}, ref)
    arcs = (j.get('data') or {}).get('archives') or []
    items = [map_archive(a) for a in arcs if isinstance(a, dict) and a.get('bvid')]
    out = {'mid': mid, 'series_id': series_id, 'items': items, 'page': page,
           'total': len(items), 'totalPages': 1}
    cache_set(key, out, 900)
    return out


COLL_SKIP_RE = re.compile(r'直播|回放|录播|杂谈|切片|整活|日常|闲聊|投稿合集$')


def up_videos_from_collections(mid, uname='', limit=150):
    """风控兜底：把该 UP 的合集/系列稿件聚合回来（不吃空间接口）。
    跳过直播回放类合集，攻略类标题排前面。"""
    items = []
    seen = set()
    try:
        colls = api_up_collections(mid)
    except BiliError:
        return items
    pools = []
    for sea in colls.get('seasons') or []:
        if COLL_SKIP_RE.search(sea.get('name') or ''):
            continue
        pools.append(('season', sea))
    for ser in colls.get('series') or []:
        if COLL_SKIP_RE.search(ser.get('name') or ''):
            continue
        pools.append(('series', ser))
    # 合集(season) 通常是作者整理的攻略集，优先
    pools.sort(key=lambda x: 0 if x[0] == 'season' else 1)
    for kind, coll in pools:
        if len(items) >= limit:
            break
        try:
            if kind == 'season':
                r = api_season_archives(mid, coll['id'], 1)
            else:
                r = api_series_archives(mid, coll['id'], 1)
        except BiliError:
            continue
        for it in r.get('items') or []:
            if it.get('bvid') in seen:
                continue
            seen.add(it.get('bvid'))
            it['author'] = uname
            it['mid'] = mid
            it['collection'] = coll.get('name') or ''
            items.append(it)
    items.sort(key=lambda x: (0 if _is_guide_title(x.get('title')) else 1, -(x.get('pubdate') or 0)))
    return items[:limit]


def api_up(mid, page, order, uname='', fast=False):
    try:
        mid = int(mid)
    except (TypeError, ValueError):
        raise BiliError('bad_request', 'UP 主 mid 不正确')
    page = max(1, int(page or 1))
    order = 'click' if order in ('click', 'stow') else 'pubdate'
    key = ('up', mid, page, order)
    hit = cache_get(key)
    if hit is not None:
        return hit
    data = None
    risk_msg = None
    # 412 是间歇性的：重试 3 次（清风控缓存 + 重置节流计时），实测多数第二次就过
    # fast=True（后台筛攻略号用）：单次尝试、短超时，不阻塞搜索
    for attempt in range(1 if fast else 3):
        if attempt:
            _cache_drop(('up_risk', mid))
            with _space_lock:
                _space_last[0] = 0.0
            time.sleep(5 * attempt)
        if cache_get(('up_risk', mid)) and attempt == 0:
            risk_msg = 'B 站空间接口暂时被风控'
            continue
        try:
            with _space_lock:
                wait = (0.6 if fast else 2.5) - (time.time() - _space_last[0])
                if wait > 0:
                    time.sleep(wait)
                s = make_session()
                try:
                    data = bili_json(s, SPACE_URL, {
                        'mid': mid,
                        'ps': 30,
                        'pn': page,
                        'order': order,
                        'platform': 'web',
                        'web_location': '1550101',
                        'order_avoided': 'true',
                        'dm_img_list': DM_IMG_LIST,
                        'dm_img_str': DM_IMG_STR,
                        'dm_cover_img_str': DM_COVER_IMG_STR,
                        'dm_img_inter': DM_IMG_INTER,
                    }, headers={
                        'Referer': 'https://space.bilibili.com/%d/video' % mid,
                        'Origin': 'https://www.bilibili.com',
                    }, signed=True, timeout=(8 if fast else 20))
                finally:
                    _space_last[0] = time.time()
            risk_msg = None
            break
        except BiliError as e:
            if e.code in ('risk', 'http', 'json', 'network'):
                cache_set(('up_risk', mid), True, 45)
                risk_msg = e.message
                data = None
            else:
                raise
    if data is not None:
        vlist = ((data.get('list') or {}).get('vlist') or [])
        items = [map_video_item(v, space=True) for v in vlist if isinstance(v, dict) and v.get('bvid')]
        pinfo = data.get('page') or {}
        total = pinfo.get('count') or pinfo.get('total') or len(items)
        ps = pinfo.get('ps') or 30
        out = {
            'mid': mid,
            'items': items,
            'page': page,
            'total': total,
            'totalPages': int(math.ceil(total / ps)) if total else 1,
            'fallback': False,
        }
        cache_set(key, out, 300)
        return out
    # 重试仍失败 → 先走合集/系列（不易风控），再走站内搜索匹配
    if page == 1 and not fast:
        try:
            coll_items = up_videos_from_collections(mid, uname)
        except BiliError:
            coll_items = []
        if coll_items:
            out = {
                'mid': mid,
                'items': coll_items,
                'page': page,
                'total': None,
                'totalPages': 1,
                'fallback': True,
                'via': 'collections',
                'message': '空间接口被风控，已改用该 UP 的合集/系列聚合（共 %d 条，按时间倒序）。' % len(coll_items),
            }
            cache_set(key, out, 180)
            return out
    if uname:
        try:
            items, num_pages = fallback_search_up(uname, mid, page, timeout=(8 if fast else 20))
        except BiliError:
            items, num_pages = [], 0
        if items:
            out = {
                'mid': mid,
                'items': items,
                'page': page,
                'total': None,
                'totalPages': num_pages or page,
                'fallback': True,
                'via': 'search',
                'message': 'B 站空间接口被风控，以下为站内搜索匹配到的投稿，可能不全；稍后重试可恢复完整列表。',
            }
            cache_set(key, out, 90)
            return out
    raise BiliError('risk', (risk_msg or 'B 站空间接口被风控') + '（合集也取不到；稍后重试）')


def api_seasons(mid, page):
    try:
        mid = int(mid)
    except (TypeError, ValueError):
        raise BiliError('bad_request', 'UP 主 mid 不正确')
    page = max(1, int(page or 1))
    key = ('seasons', mid, page)
    hit = cache_get(key)
    if hit is not None:
        return hit
    s = make_session()
    data = bili_json(s, SEASONS_URL, {'mid': mid, 'page_num': page, 'page_size': 20})
    il = data.get('items_lists') or {}
    pinfo = il.get('page') or {}
    seasons = [map_collection(x, 'season') for x in (il.get('seasons_list') or [])]
    series = [map_collection(x, 'series') for x in (il.get('series_list') or [])]
    total = pinfo.get('total') or (len(seasons) + len(series))
    ps = pinfo.get('page_size') or 20
    out = {
        'mid': mid,
        'seasons': seasons,
        'series': series,
        'page': page,
        'total': total,
        'totalPages': int(math.ceil(total / ps)) if total else 1,
    }
    cache_set(key, out, 600)
    return out


def api_collection(mid, kind, cid, page):
    try:
        mid = int(mid)
        cid = int(cid)
    except (TypeError, ValueError):
        raise BiliError('bad_request', '合集参数不正确')
    if kind not in ('season', 'series'):
        raise BiliError('bad_request', '合集类型不正确')
    page = max(1, int(page or 1))
    key = ('collection', kind, mid, cid, page)
    hit = cache_get(key)
    if hit is not None:
        return hit
    s = make_session()
    if kind == 'season':
        data = bili_json(s, SEASON_ARCHIVES_URL, {
            'mid': mid, 'season_id': cid, 'sort_reverse': 'false',
            'page_num': page, 'page_size': 30,
        })
        pinfo = data.get('page') or {}
        pnum = pinfo.get('page_num') or page
        psize = pinfo.get('page_size') or 30
        total = pinfo.get('total') or 0
    else:
        data = bili_json(s, SERIES_ARCHIVES_URL, {
            'mid': mid, 'series_id': cid, 'only_normal': 'true',
            'sort': 'desc', 'pn': page, 'ps': 30,
        })
        pinfo = data.get('page') or {}
        pnum = pinfo.get('num') or pinfo.get('page_num') or page
        psize = pinfo.get('size') or pinfo.get('page_size') or 30
        total = pinfo.get('total') or 0
    archives = [map_archive(a) for a in (data.get('archives') or [])]
    out = {
        'mid': mid,
        'kind': kind,
        'id': cid,
        'items': archives,
        'page': pnum,
        'total': total or len(archives),
        'totalPages': int(math.ceil(total / psize)) if total else 1,
        'meta': data.get('meta') or {},
    }
    cache_set(key, out, 600)
    return out


def fetch_video(bvid=None, aid=None):
    if not bvid and not aid:
        raise BiliError('bad_request', '缺少视频 ID')
    key = ('video', bvid or ('av%s' % aid))
    hit = cache_get(key)
    if hit is not None:
        return hit
    s = make_session()
    params = {'bvid': bvid} if bvid else {'aid': aid}
    data = bili_json(s, VIEW_URL, params)
    if not data.get('bvid') and bvid:
        data['bvid'] = bvid
    out = map_video_detail(data)
    cache_set(key, out, 1800)
    return out


def find_cid(video, page):
    page = max(1, int(page or 1))
    for p in video.get('pages') or []:
        if int(p.get('page') or 0) == page and p.get('cid'):
            return p.get('cid')
    return video.get('cid')


def fetch_playurl(bvid, cid, qn):
    s = make_session()
    data = bili_json(s, PLAYURL_URL, {
        'bvid': bvid,
        'cid': cid,
        'qn': qn,
        'fnval': 0,
        'fnver': 0,
        'fourk': 1,
        'platform': 'html5',
        'high_quality': 1,
        'try_look': 1,
    })
    return data


def resolve_stream(bvid, cid, force=False):
    key = ('stream', bvid, cid)
    if not force:
        hit = cache_get(key)
        if hit is not None:
            return hit
    data = fetch_playurl(bvid, cid, 64)
    accept = data.get('accept_quality') or []
    quality = data.get('quality')
    target = 64
    if 64 not in accept:
        higher = [q for q in accept if isinstance(q, (int, float)) and q > 64]
        if higher:
            target = int(min(higher))
        elif accept:
            target = int(max(accept))
    if target != 64 and quality != target:
        data2 = fetch_playurl(bvid, cid, target)
        if data2.get('quality') == target or not data2.get('durl'):
            data = data2
    durl = data.get('durl') or []
    if not durl:
        raise BiliError('no_stream', '这个视频没有可直接播放的 MP4 流')
    if len(durl) > 1:
        raise BiliError('multi_stream', '这个视频返回了多段流，内部播放暂不支持')
    info = {
        'url': durl[0].get('url'),
        'backup': durl[0].get('backup_url') or durl[0].get('backupUrl') or [],
        'quality': data.get('quality'),
        'accept': accept,
        'size': durl[0].get('size') or 0,
        'format': data.get('format') or 'mp4',
    }
    if not info['url']:
        raise BiliError('no_stream', '未取到可播放的视频地址')
    cache_set(key, info, 240)
    return info


# ---------------------------------------------------------------- auto chest nodes

def parse_timeline_lines(desc):
    items = []
    for raw in str(desc or '').replace('\r', '').split('\n'):
        line = raw.strip()
        if not line:
            continue
        matches = list(TIMESTAMP_RE.finditer(line))
        for idx, m in enumerate(matches):
            h = int(m.group(1)) if m.group(1) else 0
            minute = int(m.group(2))
            sec = int(m.group(3))
            if sec > 59:
                continue
            t = h * 3600 + minute * 60 + sec
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(line)
            text = re.sub(r'\s+', ' ', line[m.end():end].strip(' \t-—–:：|·.、'))
            parts = re.split(r'\s*[|｜]\s*', text, maxsplit=1) if text else ['']
            title = (parts[0].strip() if parts else '')[:90] or '章节'
            note = (parts[1].strip() if len(parts) > 1 else '')[:200]
            items.append({'t': t, 'title': title, 'note': note, 'source': '简介章节'})
    return items


def cluster_danmaku(hits):
    # hits: (t, text, score) — keep the strongest comment in each 3s cluster.
    hits = sorted(hits, key=lambda x: x[0])
    clusters = []
    start_t = None
    bucket = []

    def flush():
        nonlocal bucket, start_t
        if not bucket:
            return
        best = sorted(bucket, key=lambda x: (-x[2], x[1]))[0]
        text = best[1][:70]
        clusters.append({'t': int(round(start_t)), 'title': text, 'source': '弹幕'})
        bucket = []
        start_t = None

    for t, text, score in hits:
        if start_t is None:
            start_t = t
        elif t - start_t > 3.0:
            flush()
            start_t = t
        bucket.append((t, text, score))
    flush()
    return clusters


def fetch_danmaku_chest(cid):
    """返回 (nodes, dropped)。只收“点位播报”型弹幕，闲聊/情绪/第一人称全丢。"""
    key = ('dm', cid)
    hit = cache_get(key)
    if hit is not None:
        return hit
    s = make_session()
    text = None
    try:
        r = s.get(DM_XML_URL, params={'oid': cid}, timeout=20)
        if r.status_code == 200 and b'<d ' in r.content:
            text = r.content.decode('utf-8', 'ignore')
    except Exception:
        pass
    if not text:
        try:
            r = s.get(DM_XML_ALT.format(cid=cid), timeout=20)
            if r.status_code == 200:
                text = r.content.decode('utf-8', 'ignore')
        except Exception:
            pass
    hits = []
    dropped = 0
    if text:
        for m in re.finditer(r'<d p="([^"]+)">(.*?)</d>', text, re.S):
            p = m.group(1)
            raw = strip_html(m.group(2))
            if not raw or len(raw) > 220:
                continue
            if not CHEST_RE.search(raw):
                continue
            try:
                t = float(p.split(',')[0])
            except (ValueError, IndexError):
                continue
            if t < 0:
                continue
            if DM_NEG_RE.search(raw) or DM_QUESTION_RE.search(raw) or DM_CHATTER_RE.search(raw):
                dropped += 1
                continue
            if len(raw) > 40:
                dropped += 1
                continue
            place = bool(DM_PLACE_RE.search(raw))
            action = bool(DM_ACTION_RE.search(raw))
            if not (place or action):
                dropped += 1
                continue
            conf = 0.5 + (0.15 if (place and action) else 0.0) + (0.05 if len(raw) <= 20 else 0.0)
            hits.append((t, raw[:90], conf))
    # 同 3 秒窗口内多条点位弹幕 = 共识，权重上调；单条不够硬就丢
    hits.sort(key=lambda x: x[0])
    nodes = []
    i = 0
    while i < len(hits):
        j = i
        while j + 1 < len(hits) and hits[j + 1][0] - hits[i][0] <= 3.0:
            j += 1
        grp = hits[i:j + 1]
        tt = sum(x[0] for x in grp) / len(grp)
        best = max(grp, key=lambda x: x[2])
        conf = best[2] + (0.2 if len(grp) >= 2 else 0.0)
        if conf >= CONF_MIN:
            nodes.append({'t': int(round(tt)), 'title': best[1][:90],
                          'note': '来源：弹幕', 'source': '弹幕',
                          'confidence': round(min(conf, 0.9), 2)})
        else:
            dropped += len(grp)
        i = j + 1
    out = (nodes, dropped)
    if text:
        cache_set(key, out, 1800)
    return out


def fetch_view_points(bvid, cid):
    """B 站官方章节/看点（player/v2 的 view_points），最准的来源。"""
    key = ('vp', bvid, cid)
    hit = cache_get(key)
    if hit is not None:
        return hit
    out = []
    try:
        s = make_session()
        data = bili_json(s, PLAYER_V2_URL, {'bvid': bvid, 'cid': cid}, timeout=15)
        for v in data.get('view_points') or []:
            if not isinstance(v, dict):
                continue
            try:
                t = int(float(v.get('from') or 0))
            except (TypeError, ValueError):
                continue
            content = strip_html(v.get('content') or '').strip()
            if content:
                out.append({'t': t, 'title': content[:90], 'note': '来源：章节',
                            'source': '章节', 'confidence': 1.0})
    except Exception:
        pass
    out.sort(key=lambda x: x['t'])
    cache_set(key, out, 1800)
    return out


def fetch_comment_chest(aid):
    """置顶/热门评论里的时间轴（UP 常把点位表贴评论区）。"""
    key = ('cm', aid)
    hit = cache_get(key)
    if hit is not None:
        return hit
    out = []
    try:
        s = make_session()
        data = bili_json(s, COMMENT_URL, {'type': 1, 'oid': aid, 'mode': 3,
                                          'next': 0, 'plat': 1, 'ps': 20}, timeout=15)
        msgs = []
        top = data.get('top') or {}
        for slot in ('upper', 'vote'):
            item = top.get(slot)
            if isinstance(item, dict, ) and (item.get('content') or {}).get('message'):
                msgs.append(item['content']['message'])
        for r in data.get('replies') or []:
            msg = ((r.get('content') or {}).get('message') or '')
            if msg:
                msgs.append(msg)
        seen = set()
        for msg in msgs:
            for x in parse_timeline_lines(msg):
                if not (CHEST_RE.search(x['title']) or CHEST_RE.search(x.get('note') or '')):
                    continue
                if x['t'] in seen:
                    continue
                seen.add(x['t'])
                out.append({'t': x['t'], 'title': x['title'][:90], 'note': '来源：评论',
                            'source': '评论', 'confidence': 0.9})
    except Exception:
        pass
    out.sort(key=lambda x: x['t'])
    cache_set(key, out, 1800)
    return out


def fetch_subtitle_chest(bvid, cid, duration=None):
    """B 站 AI 字幕。注意：player/v2 每次可能返回**不同 id** 的字幕（有的不是这条视频的），
    用「末句时间 ≈ 视频时长」筛出属于本视频的那一份，其余丢弃。"""
    key = ('sub', bvid, cid, int(duration or 0))
    hit = cache_get(key)
    if hit is not None:
        return hit
    out = []
    ok = False
    try:
        s = make_session()
        urls = {}
        for _ in range(6):
            try:
                data = bili_json(s, PLAYER_V2_URL, {'bvid': bvid, 'cid': cid}, timeout=15)
            except Exception:
                continue
            ok = True
            for item in ((data.get('subtitle') or {}).get('subtitles') or [])[:2]:
                url = item.get('subtitle_url') or ''
                if url.startswith('//'):
                    url = 'https:' + url
                if url:
                    urls.setdefault(str(item.get('id') or url), url)
            if len(urls) >= 4:
                break
        best = None  # (diff, body)
        for _id, url in urls.items():
            try:
                body = (s.get(url, timeout=20).json().get('body') or [])
            except Exception:
                continue
            if not body:
                continue
            last = max(float(l.get('to') or l.get('from') or 0) for l in body)
            if duration:
                diff = abs(last - float(duration))
                if diff > max(15.0, float(duration) * 0.05):
                    continue
            else:
                diff = 0.0
            if best is None or diff < best[0]:
                best = (diff, body)
        if best:
            for line in best[1]:
                content = strip_html(line.get('content') or '')
                if not content or not CHEST_RE.search(content) or DM_NEG_RE.search(content):
                    continue
                if SUB_NOISE_RE.search(content):
                    continue
                try:
                    t = float(line.get('from') or 0)
                except (TypeError, ValueError):
                    continue
                out.append({'t': int(round(t)), 'title': content[:90], 'source': '字幕', 'confidence': 0.9})
    except Exception:
        pass
    if ok:
        cache_set(key, out, 1800 if out else 300)
    return out


def api_nodes(bvid, cid=None, page=1):
    video = fetch_video(bvid=bvid)
    page = max(1, int(page or 1))
    if not cid:
        cid = find_cid(video, page)
    if not cid:
        raise BiliError('bad_request', '找不到对应的视频分 P')
    key = ('nodes', video.get('bvid'), cid, page)
    hit = cache_get(key)
    if hit is not None:
        return hit

    duration = video.get('duration') or 0
    page_duration = 0
    for p in video.get('pages') or []:
        if int(p.get('page') or 0) == page:
            page_duration = int(p.get('duration') or 0)
            break
    if not page_duration:
        page_duration = duration
    desc = video.get('desc') or ''
    desc_items = []
    if page == 1 and desc:
        desc_items = [x for x in parse_timeline_lines(desc) if not duration or x['t'] <= duration + 5]
    desc_chest = [dict(x, source='简介', confidence=0.95) for x in desc_items if CHEST_RE.search(x['title'])]
    chapters = []
    try:
        chapters = fetch_view_points(video.get('bvid'), cid)
    except Exception:
        chapters = []
    comments = []
    try:
        comments = fetch_comment_chest(video.get('aid'))
    except Exception:
        comments = []
    subtitle = []
    try:
        subtitle = fetch_subtitle_chest(video.get('bvid'), cid, page_duration)
    except Exception:
        subtitle = []
    danmaku, dm_dropped = [], 0
    try:
        danmaku, dm_dropped = fetch_danmaku_chest(cid)
    except Exception:
        danmaku, dm_dropped = [], 0

    pri = {'章节': 0, '简介': 1, '评论': 2, '字幕': 3, '弹幕': 4}

    def order(src):
        return pri.get(src, 9)

    cand = []
    for x in desc_chest:
        cand.append(x)
    cand.extend(chapters)
    cand.extend(comments)
    cand.extend(subtitle)
    cand.extend(danmaku)
    cand.sort(key=lambda x: (x['t'], order(x['source'])))
    merged = []
    for c in cand:
        win = 2.5
        if merged and c['source'] == '字幕' and merged[-1]['source'] == '字幕':
            win = 10.0  # 同一宝箱的“这里有个宝箱”+“来开启一下”只算一个节点
        if merged and abs(c['t'] - merged[-1]['t']) <= win:
            if order(c['source']) < order(merged[-1]['source']):
                merged[-1] = c
            continue
        merged.append(c)
    if not merged and desc_items:
        merged = [{'t': x['t'], 'title': x['title'], 'source': '简介章节',
                   'confidence': 0.7, 'note': x.get('note', '')} for x in desc_items]
        kind = 'chapter'
    elif merged:
        kind = 'chapter' if all(x['source'] in ('章节', '简介章节') for x in merged) else 'chest'
    else:
        kind = 'none'

    nodes = []
    for x in sorted(merged, key=lambda y: y['t'])[:200]:
        note = '来源：' + x['source']
        extra = (x.get('note') or '').strip()
        if extra and extra != note:
            note += ' · ' + extra
        nodes.append({
            't': int(max(0, min(x['t'], page_duration + 5 if page_duration else x['t']))),
            'title': (x['title'] or '宝箱')[:90],
            'note': note[:300],
            'source': x['source'],
            'confidence': round(float(x.get('confidence') or 0.5), 2),
        })
    hint = ''
    if not nodes:
        bits = []
        page_list = video.get('pages') or []
        if len(page_list) > 1:
            sample = ' / '.join('P%d %s' % (p.get('page') or 0, (p.get('part') or '')[:18])
                                for p in page_list[:4] if p.get('part'))
            bits.append('分P标题里有区域/编号（共 %d 个分P%s），用顶部选集下拉切换'
                        % (len(page_list), ('，如前几个：' + sample) if sample else ''))
        if not desc_items:
            bits.append('简介没有时间戳')
        if not chapters:
            bits.append('没有官方章节')
        bits.append('弹幕已过滤 %d 条闲聊' % dm_dropped)
        bits.append('可在步骤区「＋ 步骤」手动添加，或「导入文本」贴时间轴')
        hint = '未生成节点：' + '；'.join(bits)
    out = {
        'bvid': video.get('bvid'),
        'cid': cid,
        'page': page,
        'title': video.get('title'),
        'duration': duration,
        'kind': kind,
        'nodes': nodes,
        'counts': {
            'desc': len(desc_chest),
            'danmaku': len(danmaku),
            'danmaku_dropped': dm_dropped,
            'subtitle': len(subtitle),
            'chapters': len(chapters),
            'comments': len(comments),
        },
        'hint': hint,
    }
    # 空结果别缓存 30 分钟：网络抖动一次就会把“没有节点”钉死
    cache_set(key, out, 1800 if nodes else 60)
    return out


# ---------------------------------------------------------------- douyin source

DY_UA = ('Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 '
         '(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1')
DY_HOST_RE = re.compile(r'(^|\.)(douyin\.com|iesdouyin\.com|snssdk\.com|douyinvod\.com|bytecdn\.cn|zjcdn\.com|ixigua\.com)$')
DY_ID_RE = re.compile(r'/(?:video|shipin|note)/(\d{10,})')
DY_SHARE_URL = 'https://www.iesdouyin.com/share/video/%s/'


def _dy_extract_input(text):
    text = str(text or '').strip()
    m = re.search(r'https?://[^\s\'"<>]+', text)
    if m:
        return m.group(0).rstrip('，。,.!！?？)）]】')
    m = re.search(r'\b(\d{15,25})\b', text)
    if m:
        return 'https://www.douyin.com/video/' + m.group(1)
    return ''


def _dy_video_id(url):
    m = DY_ID_RE.search(url or '')
    if m:
        return m.group(1)
    m = re.search(r'[?&](?:modal_id|vid|aweme_id|item_id)=(\d{10,})', url or '')
    if m:
        return m.group(1)
    return ''


def _dy_parse_router(html_text):
    """从分享页 HTML 里取 window._ROUTER_DATA 的 JSON，再挑出 videoInfoRes.item_list[0]。"""
    i = html_text.find('window._ROUTER_DATA')
    if i < 0:
        return None
    j = html_text.find('{', i)
    if j < 0:
        return None
    depth = 0
    end = None
    in_str = False
    esc = False
    for k in range(j, len(html_text)):
        ch = html_text[k]
        if in_str:
            if esc:
                esc = False
            elif ch == '\\':
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
            if depth == 0:
                end = k + 1
                break
    if not end:
        return None
    try:
        data = json.loads(html_text[j:end])
    except Exception:
        return None
    ld = data.get('loaderData') or {}
    for v in ld.values():
        if not isinstance(v, dict):
            continue
        ir = v.get('videoInfoRes')
        if isinstance(ir, dict):
            items = ir.get('item_list') or []
            if items:
                return items[0]
    return None


def _dy_play_urls(item):
    video = item.get('video') or {}
    urls = []
    for key in ('play_addr', 'play_addr_h264'):
        pa = video.get(key) or {}
        for u in (pa.get('url_list') or []):
            if isinstance(u, str) and u:
                # 分享页给的是带水印的 playwm，换成 play 拿无水印流
                urls.append(u.replace('/playwm/', '/play/'))
    dedup = []
    for u in urls:
        if u not in dedup:
            dedup.append(u)
    return dedup


def gen_douyin_info(vid):
    """按视频 id 拉分享页 → 解析 _ROUTER_DATA → 归一化。"""
    key = ('dy', vid)
    hit = cache_get(key)
    if hit is not None:
        return hit
    s = requests.Session()
    s.headers.update({'User-Agent': DY_UA, 'Accept-Language': 'zh-CN,zh;q=0.9',
                      'Referer': 'https://www.douyin.com/'})
    try:
        r = s.get(DY_SHARE_URL % vid, timeout=20)
    except requests.RequestException:
        raise BiliError('network', '连接抖音失败')
    item = _dy_parse_router(r.content.decode('utf-8', 'ignore'))
    if not item:
        raise BiliError('notfound', '没有解析到抖音视频（可能已删除、私密或需要验证）')
    desc = str(item.get('desc') or '').strip()
    video = item.get('video') or {}
    cover = ''
    cl = ((video.get('cover') or {}).get('url_list') or [])
    if cl:
        cover = str(cl[0])
    author = ((item.get('author') or {}).get('nickname') or '')
    try:
        duration = int(video.get('duration') or 0) // 1000
    except (TypeError, ValueError):
        duration = 0
    nodes = []
    for x in parse_timeline_lines(desc):
        nodes.append({'t': x['t'], 'title': (x['title'] or '步骤')[:90],
                      'note': '来源：抖音简介', 'source': '简介'})
    urls = _dy_play_urls(item)
    out = {'source': 'douyin', 'aweme_id': str(item.get('aweme_id') or vid),
           'title': ((desc.split('\n')[0] if desc else '抖音视频')[:80]),
           'desc': desc[:2000], 'author': author, 'cover': cover,
           'author_sec_uid': str((item.get('author') or {}).get('sec_uid') or ''),
           'duration': duration, 'urls': urls[:4], 'url': (urls[0] if urls else ''),
           'nodes': nodes}
    cache_set(key, out, 1800)
    return out


def api_douyin_parse(text):
    raw = str(text or '').strip()
    url = _dy_extract_input(raw)
    if not url:
        raise BiliError('bad_request', '没有找到抖音链接')
    vid = _dy_video_id(url)
    if not vid:
        try:
            r = requests.get(url, headers={'User-Agent': DY_UA}, timeout=15, allow_redirects=True)
        except requests.RequestException:
            raise BiliError('network', '连接抖音失败')
        vid = _dy_video_id(r.url or url)
    if not vid:
        raise BiliError('bad_request', '无法从链接里取出视频 id')
    return gen_douyin_info(vid)


DY_PC_UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
            '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36')
DY_BASE_PARAMS = {
    'device_platform': 'webapp', 'aid': '6383', 'channel': 'channel_pc_web',
    'pc_client_type': '1', 'version_code': '170400', 'version_name': '17.4.0',
    'cookie_enabled': 'true', 'platform': 'PC', 'screen_width': '1440',
    'screen_height': '900', 'browser_language': 'zh-CN', 'browser_platform': 'Win32',
    'browser_name': 'Chrome', 'browser_version': '131.0.0.0', 'browser_online': 'true',
    'engine_name': 'Blink', 'engine_version': '131.0.0.0', 'os_name': 'Windows',
    'os_version': '10', 'cpu_core_num': '8', 'device_memory': '8', 'downlink': '10',
    'effective_type': '4g', 'round_trip_time': '50',
}


def _dy_pc_session():
    s = requests.Session()
    s.headers.update({'User-Agent': DY_PC_UA, 'Referer': 'https://www.douyin.com/',
                      'Accept-Language': 'zh-CN,zh;q=0.9'})
    ck = (os.environ.get('DOUYIN_COOKIE') or '').strip() or _cfg_value('douyin', 'cookie')
    if ck:
        for part in ck.split(';'):
            if '=' in part:
                k, v = part.split('=', 1)
                try:
                    s.cookies.set(k.strip(), v.strip(), domain='.douyin.com')
                except Exception:
                    pass
    return s


def _dy_sign(params):
    tools_dir = os.path.join(ROOT, 'tools', 'dy_abogus')
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    try:
        from abogus import ABogus
    except Exception as e:
        raise BiliError('dy_sign', '缺少 a_bogus 签名模块（tools/dy_abogus/abogus.py 或 gmssl）：%s' % str(e)[:60])
    p = dict(params)
    p['a_bogus'] = ABogus(DY_PC_UA).generate_a_bogus(p)
    return p


def _dy_norm_brief(it):
    desc = str(it.get('desc') or '').strip()
    video = it.get('video') or {}
    cover = ''
    cl = ((video.get('cover') or {}).get('url_list') or [])
    if cl:
        cover = str(cl[0])
    urls = _dy_play_urls(it)
    try:
        dur = int(video.get('duration') or 0) // 1000
    except (TypeError, ValueError):
        dur = 0
    return {'source': 'douyin', 'aweme_id': str(it.get('aweme_id') or ''),
            'title': (desc[:90] or '抖音视频'), 'desc': desc[:300],
            'author': ((it.get('author') or {}).get('nickname') or ''),
            'cover': cover, 'duration': dur, 'url': (urls[0] if urls else '')}


def api_douyin_search(q, cursor=0):
    q = str(q or '').strip()
    if not q:
        raise BiliError('bad_request', '缺少搜索词')
    s = _dy_pc_session()
    p = dict(DY_BASE_PARAMS)
    p.update({'search_channel': 'aweme_video_web', 'keyword': q, 'search_source': 'normal_search',
              'query_correct_type': '1', 'is_filter_search': '0', 'from_group_id': '',
              'offset': str(int(cursor or 0)), 'count': '10'})
    p = _dy_sign(p)
    try:
        r = s.get('https://www.douyin.com/aweme/v1/web/general/search/single/', params=p, timeout=20)
    except requests.RequestException:
        raise BiliError('network', '连接抖音失败')
    if r.status_code != 200:
        raise BiliError('dy_http', '抖音返回 HTTP %d（多半要在 config.ini [douyin] 填 cookie）' % r.status_code)
    try:
        j = r.json()
    except Exception:
        raise BiliError('json', '抖音返回了非 JSON 数据')
    sc = j.get('status_code') or 0
    if sc != 0:
        raise BiliError('dy_%s' % sc, (j.get('status_msg') or ('抖音搜索失败(%s)' % sc)) + '；需在 config.ini [douyin] cookie 填登录后的 Cookie')
    items = []
    for d in (j.get('data') or []):
        aw = d.get('aweme_info') or d
        if isinstance(aw, dict) and aw.get('aweme_id'):
            items.append(_dy_norm_brief(aw))
    return {'items': items, 'cursor': j.get('cursor') or 0, 'has_more': bool(j.get('has_more'))}


def api_douyin_user(sec_uid, cursor=0):
    sec = str(sec_uid or '').strip()
    if not sec:
        raise BiliError('bad_request', '缺少 sec_uid')
    s = _dy_pc_session()
    p = dict(DY_BASE_PARAMS)
    p.update({'sec_user_id': sec, 'count': '18', 'max_cursor': str(int(cursor or 0))})
    p = _dy_sign(p)
    try:
        r = s.get('https://www.douyin.com/aweme/v1/web/aweme/post/', params=p, timeout=20)
    except requests.RequestException:
        raise BiliError('network', '连接抖音失败')
    if r.status_code != 200:
        raise BiliError('dy_http', '抖音返回 HTTP %d（多半要在 config.ini [douyin] 填 cookie，需含 UIFID）' % r.status_code)
    try:
        j = r.json()
    except Exception:
        raise BiliError('json', '抖音返回了非 JSON 数据')
    items = [_dy_norm_brief(x) for x in (j.get('aweme_list') or [])]
    return {'sec_uid': sec, 'items': items, 'max_cursor': j.get('max_cursor') or 0,
            'has_more': bool(j.get('has_more'))}


_DY_BROWSER = {'proc': None, 'port': 0, 'profile': '', 'verified': False, 'state': 'idle', 'message': ''}


def _dy_browser_profile(verify=False):
    """verify=True 用持久化 profile（人工过验证后长期复用）；否则用一次性临时 profile。"""
    if verify:
        base = os.path.join(ROOT, 'data', 'dy-verify-profile')
        os.makedirs(base, exist_ok=True)
        return base
    return tempfile.mkdtemp(prefix='guiderun-dy-')


def _cdp_connect(port, timeout=8):
    import websocket
    r = requests.get('http://127.0.0.1:%d/json' % port, timeout=4)
    for t in r.json():
        if t.get('type') == 'page' and t.get('webSocketDebuggerUrl'):
            ws = websocket.create_connection(t['webSocketDebuggerUrl'], timeout=timeout,
                                             suppress_origin=True)
            return ws
    raise BiliError('cdp', '浏览器里没有可用页面')


def _cdp_send(ws, mid, method, params=None):
    ws.send(json.dumps({'id': mid, 'method': method, 'params': params or {}}))


def _cdp_wait_result(ws, mid, tries=40):
    for _ in range(tries):
        try:
            m = json.loads(ws.recv())
        except Exception:
            return None
        if m.get('id') == mid:
            return m.get('result') or {}
    return None


def _cdp_inject_cookies(ws, cookies):
    n = 0
    mid = 100
    for c in cookies:
        mid += 1
        _cdp_send(ws, mid, 'Network.setCookie', {'name': c['name'], 'value': c['value'],
                                                 'domain': '.douyin.com', 'path': '/', 'secure': True})
        if _cdp_wait_result(ws, mid, 10):
            n += 1
    return n


def _dy_cookie_list():
    ck = (os.environ.get('DOUYIN_COOKIE') or '').strip() or _cfg_value('douyin', 'cookie')
    out = []
    for part in ck.split(';'):
        part = part.strip()
        if '=' not in part:
            continue
        k, v = part.split('=', 1)
        if k.strip():
            out.append({'name': k.strip(), 'value': v.strip()})
    return out


def _cdp_goto_capture(port, url, match_re, wait_ms=12000, inject=True):
    """打开页面，等它自己发请求，把匹配 match_re 的响应 body 读回来。"""
    ws = _cdp_connect(port)
    try:
        _cdp_send(ws, 1, 'Network.enable')
        _cdp_wait_result(ws, 1)
        _cdp_send(ws, 2, 'Page.enable')
        _cdp_wait_result(ws, 2)
        if inject:
            _cdp_inject_cookies(ws, _dy_cookie_list())
        _cdp_send(ws, 3, 'Page.navigate', {'url': url})
        _cdp_wait_result(ws, 3)
        found = []
        deadline = time.time() + wait_ms / 1000.0
        ws.settimeout(1.0)
        while time.time() < deadline:
            try:
                msg = json.loads(ws.recv())
            except Exception:
                continue
            if msg.get('method') == 'Network.responseReceived':
                u = ((msg.get('params') or {}).get('response') or {}).get('url') or ''
                if re.search(match_re, u):
                    found.append((msg['params']['requestId'], u))
                    if len(found) >= 3:
                        break
        bodies = []
        mid = 500
        for rid, u in found:
            mid += 1
            _cdp_send(ws, mid, 'Network.getResponseBody', {'requestId': rid})
            res = _cdp_wait_result(ws, mid, 12)
            if not res:
                continue
            txt = res.get('body') or ''
            if res.get('base64Encoded'):
                try:
                    txt = base64.b64decode(txt).decode('utf-8', 'ignore')
                except Exception:
                    continue
            try:
                bodies.append(json.loads(txt))
            except Exception:
                continue
        return bodies
    finally:
        try:
            ws.close()
        except Exception:
            pass


def _dy_browser_open(headless=True, profile=None, url='about:blank'):
    edge = _edge_exe()
    if not edge:
        raise BiliError('no_edge', '找不到 Edge，无法用浏览器模式取抖音数据')
    port = _free_port()
    prof = profile or _dy_browser_profile(False)
    args = [edge, '--remote-debugging-port=%d' % port, '--user-data-dir=' + prof,
            '--no-first-run', '--no-default-browser-check', '--remote-allow-origins=*',
            '--disable-blink-features=AutomationControlled', '--window-size=1280,900']
    if os.name != 'nt':
        args += ['--no-sandbox', '--disable-dev-shm-usage']
    if headless:
        args.append('--headless=new')
    args.append(url)
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    # 等 CDP 端口起来
    for _ in range(40):
        time.sleep(0.5)
        try:
            requests.get('http://127.0.0.1:%d/json/version' % port, timeout=1)
            return proc, port, prof
        except Exception:
            continue
    try:
        proc.terminate()
    except Exception:
        pass
    raise BiliError('cdp', '浏览器启动超时')


def _dy_browser_close(proc, prof, keep_profile=False):
    try:
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=4)
            except Exception:
                proc.kill()
    except Exception:
        pass
    if prof and not keep_profile:
        shutil.rmtree(prof, ignore_errors=True)


def _dy_norm_aweme(a):
    desc = str(a.get('desc') or '').strip()
    video = a.get('video') or {}
    dur = 0
    try:
        dur = int(video.get('duration') or 0) // 1000
    except (TypeError, ValueError):
        dur = 0
    cover = ''
    cl = ((video.get('cover') or {}).get('url_list') or []) or \
         ((video.get('origin_cover') or {}).get('url_list') or [])
    if cl:
        cover = str(cl[0])
    stat = a.get('statistics') or {}
    return {'source': 'douyin', 'aweme_id': str(a.get('aweme_id') or ''),
            'title': (desc[:90] or '抖音视频'), 'desc': desc[:400],
            'author': ((a.get('author') or {}).get('nickname') or ''),
            'author_sec_uid': ((a.get('author') or {}).get('sec_uid') or ''),
            'cover': cover, 'duration': dur,
            'play': stat.get('play_count') or 0,
            'pubdate': a.get('create_time') or 0,
            'url': 'https://www.douyin.com/video/' + str(a.get('aweme_id') or '')}


def api_douyin_user_browser(sec_uid, cursor=0):
    """浏览器模式：真浏览器发签名请求，我们只读回流。"""
    sec = str(sec_uid or '').strip()
    if not sec:
        raise BiliError('bad_request', '缺少 sec_uid')
    key = ('dyuser', sec, int(cursor or 0))
    hit = cache_get(key)
    if hit is not None:
        return hit
    url = 'https://www.douyin.com/user/' + sec
    proc, port, prof = _dy_browser_open(True)
    try:
        bodies = _cdp_goto_capture(port, url, r'/aweme/post/', 15000)
    finally:
        _dy_browser_close(proc, prof)
    if not bodies:
        raise BiliError('dy_browser', '浏览器模式没抓到作品列表（可能撞验证码或页面结构变了）')
    j = bodies[0]
    items = [_dy_norm_aweme(a) for a in (j.get('aweme_list') or []) if isinstance(a, dict)]
    out = {'sec_uid': sec, 'items': items, 'max_cursor': j.get('max_cursor') or 0,
           'has_more': bool(j.get('has_more')), 'via': 'browser'}
    cache_set(key, out, 600)
    return out


def api_douyin_search_browser(q, page=1):
    """浏览器模式搜索。若「抖音验证」窗口还开着，复用它（同 profile 不能开第二个实例）。"""
    q = str(q or '').strip()
    if not q:
        raise BiliError('bad_request', '缺少搜索词')
    prof = _dy_browser_profile(True)
    url = 'https://www.douyin.com/search/%s?type=video' % urllib.parse.quote(q)
    live_port = 0
    proc = _DY_BROWSER.get('proc')
    if proc and proc.poll() is None and _DY_BROWSER.get('port'):
        try:
            requests.get('http://127.0.0.1:%d/json/version' % _DY_BROWSER['port'], timeout=2)
            live_port = _DY_BROWSER['port']
        except Exception:
            live_port = 0
    if live_port:
        bodies = _cdp_goto_capture(live_port, url, r'general/search|search/item', 15000, inject=False)
    else:
        proc2, port, prof2 = _dy_browser_open(True, prof, 'https://www.douyin.com/')
        try:
            bodies = _cdp_goto_capture(port, url, r'general/search|search/item', 15000)
        finally:
            _dy_browser_close(proc2, prof2, keep_profile=True)
    for j in bodies:
        items = []
        for d in (j.get('data') or []):
            aw = d.get('aweme_info') or d
            if isinstance(aw, dict) and aw.get('aweme_id'):
                items.append(_dy_norm_aweme(aw))
        if items:
            return {'items': items, 'cursor': j.get('cursor') or 0,
                    'has_more': bool(j.get('has_more')), 'via': 'browser'}
    hint = '请先点菜单里的「抖音验证」过一次验证'
    if os.name != 'nt' and not (os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')):
        hint = '手机上请在 config.ini 的 [douyin] cookie 填登录后的 Cookie'
    raise BiliError('dy_verify', '抖音搜索仍被验证码拦住；' + hint)


def api_douyin_verify_start(body):
    """打开可见窗口，让用户人工过验证码；profile 持久保存，之后搜索复用。"""
    prof = _dy_browser_profile(True)
    with _LOGIN_LOCK:
        if _DY_BROWSER.get('proc') and _DY_BROWSER['proc'].poll() is None:
            return {'state': 'running', 'message': '验证窗口已打开，请在窗口里完成验证'}
    proc, port, _p = _dy_browser_open(False, prof, 'https://www.douyin.com/search/%E5%8E%9F%E7%A5%9E?type=video')
    _DY_BROWSER.update(proc=proc, port=port, profile=prof, state='running',
                       message='已打开验证窗口：过掉验证码后，窗口留着别关，回应用里点「抖音搜索」即可')
    return {'state': 'running', 'message': _DY_BROWSER['message']}


def api_douyin_verify_status():
    proc = _DY_BROWSER.get('proc')
    alive = bool(proc and proc.poll() is None)
    return {'state': _DY_BROWSER.get('state') or 'idle', 'alive': alive,
            'message': _DY_BROWSER.get('message') or '',
            'profile': 'data/dy-verify-profile' if os.path.isdir(_dy_browser_profile(True)) else ''}


def api_douyin_verify_stop():
    proc = _DY_BROWSER.get('proc')
    try:
        if proc and proc.poll() is None:
            proc.terminate()
    except Exception:
        pass
    _DY_BROWSER.update(proc=None, state='idle', message='')
    return {'state': 'idle'}


def api_douyin_verify_probe():
    """探测「抖音验证」窗口现在到底是什么状态：出了搜索结果？还是还在验证码页？"""
    proc = _DY_BROWSER.get('proc')
    port = _DY_BROWSER.get('port') or 0
    if not (proc and proc.poll() is None and port):
        return {'state': 'closed', 'message': '验证窗口没开（先点「抖音验证」）', 'results': 0}
    try:
        ws = _cdp_connect(port)
    except BiliError:
        return {'state': 'closed', 'message': '连不上验证窗口（可能刚被关掉）', 'results': 0}
    expr = ("(function(){"
            "var t=document.title||'';"
            "var body=(document.body?document.body.innerText:'').slice(0,400);"
            "var items=document.querySelectorAll('li[data-e2e=\"search-result-item\"],"
            "[data-e2e=\"scroll-list\"] li, ul li a[href*=\"/video/\"]').length;"
            "var cap=/验证|滑块|拖动|安全验证/.test(t+body);"
            "return JSON.stringify({title:t,items:items,captcha:cap,"
            "url:location.href.slice(0,120),head:body.replace(/\\s+/g,' ').slice(0,120)});"
            "})()")
    try:
        _cdp_send(ws, 1, 'Runtime.enable')
        _cdp_wait_result(ws, 1)
        _cdp_send(ws, 2, 'Runtime.evaluate', {'expression': expr, 'returnByValue': True})
        res = _cdp_wait_result(ws, 2, 12) or {}
        val = ((res.get('result') or {}).get('value')) or '{}'
        info = json.loads(val)
    except Exception as e:
        return {'state': 'unknown', 'message': '读取窗口失败：%s' % str(e)[:60], 'results': 0}
    finally:
        try:
            ws.close()
        except Exception:
            pass
    title = str(info.get('title') or '')
    items = int(info.get('items') or 0)
    if '验证码' in title or (info.get('captcha') and items == 0):
        return {'state': 'captcha', 'results': items, 'title': title,
                'message': '还在验证码页：请在窗口里把滑块/图片验证做完'}
    if items > 0:
        return {'state': 'ok', 'results': items, 'title': title,
                'message': '已通过验证：窗口里能出搜索列表了（%d 条），保持窗口开着就能搜' % items}
    return {'state': 'unknown', 'results': items, 'title': title,
            'message': '窗口开着但没看到搜索列表，标题：%s' % (title[:40] or '(空)')}


def serve_dy_proxy(handler, qs):
    vid = (qs.get('id') or [''])[0].strip()
    urls = []
    if vid:
        info = gen_douyin_info(vid)
        urls = list(info.get('urls') or [])
        if info.get('url') and info['url'] not in urls:
            urls.append(info['url'])
    else:
        u = (qs.get('url') or [''])[0].strip()
        if u:
            urls = [u]
    if not urls:
        handler.send_error(404, 'no douyin stream')
        return
    headers = dict(VIDEO_HEADERS)
    headers['User-Agent'] = DY_UA
    headers['Referer'] = 'https://www.douyin.com/'
    rng = handler.headers.get('Range')
    if rng:
        headers['Range'] = rng
    resp = None
    for u in urls:
        host = urllib.parse.urlparse(u).hostname or ''
        if not DY_HOST_RE.search(host):
            continue
        try:
            r = requests.get(u, headers=headers, stream=True, timeout=(10, 60), allow_redirects=True)
        except requests.RequestException:
            continue
        if r.status_code in (200, 206):
            resp = r
            break
        r.close()
    if resp is None:
        handler.send_error(502, 'douyin stream unavailable')
        return
    try:
        handler.send_response(resp.status_code)
        copy_range_headers(resp, handler)
        handler.send_header('Connection', 'close')
        handler.send_header('Cache-Control', 'private, max-age=300')
        handler.end_headers()
        handler.close_connection = True
        if handler.command == 'HEAD':
            return
        try:
            for chunk in resp.iter_content(chunk_size=64 * 1024):
                if chunk:
                    handler.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass
    finally:
        resp.close()


# ---------------------------------------------------------------- proxy

def copy_range_headers(upstream, handler):
    for name in ('Content-Type', 'Content-Length', 'Content-Range', 'Accept-Ranges',
                 'Last-Modified', 'ETag'):
        val = upstream.headers.get(name)
        if val:
            handler.send_header(name, val)


def serve_proxy(handler, qs):
    bvid = (qs.get('bvid') or [''])[0]
    try:
        cid = int((qs.get('cid') or ['0'])[0])
    except ValueError:
        cid = 0
    if not bvid or not cid:
        handler.send_error(400, 'missing bvid/cid')
        return
    force = False
    attempt = 0
    resp = None
    info = None
    while attempt < 4:
        try:
            info = resolve_stream(bvid, cid, force=force)
        except BiliError as e:
            handler.send_error(502, str(e.message))
            return
        force = False
        urls = [info.get('url')] + list(info.get('backup') or [])
        for u in urls:
            if not u:
                continue
            headers = dict(VIDEO_HEADERS)
            rng = handler.headers.get('Range')
            if rng:
                headers['Range'] = rng
            if_range = handler.headers.get('If-Range')
            if if_range:
                headers['If-Range'] = if_range
            try:
                r = requests.get(u, headers=headers, stream=True, timeout=(10, 60))
            except requests.RequestException:
                continue
            if r.status_code in (200, 206):
                resp = r
                break
            r.close()
        if resp is not None:
            break
        if attempt == 0:
            force = True
        attempt += 1

    if resp is None:
        handler.send_error(502, 'upstream stream unavailable')
        return

    try:
        handler.send_response(resp.status_code)
        copy_range_headers(resp, handler)
        handler.send_header('Connection', 'close')
        handler.send_header('Cache-Control', 'private, max-age=300')
        handler.end_headers()
        handler.close_connection = True
        if handler.command == 'HEAD':
            return
        try:
            for chunk in resp.iter_content(chunk_size=64 * 1024):
                if not chunk:
                    continue
                handler.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass
    finally:
        resp.close()


# ---------------------------------------------------------------- watch (ADB + OCR)

# When a chest node pauses the video, the local server can read the phone
# screen (ADB screencap) and look for common "collection completed" reward
# text. Screenshots are analysed in memory/temp and are never uploaded.
WATCH_TIMEOUT = 600
WATCH_STALE = 120
WATCH_MAX_DIM = 1280
DEFAULT_WATCH_KEYWORDS = [
    '获得', '已获得', '原石', '摩拉', '冒险阅历', '大英雄的经验', '精锻用魔矿',
    '星琼', '信用点', '星声', '贝币', '钻石', '奖励', '收集完成', '已收集', '完成收集',
]

_watch_lock = threading.Lock()
_watch = {
    'session': '', 'stop': None, 'thread': None, 'active': False,
    'state': 'idle', 'message': '', 'keyword': '', 'started': 0.0,
    'last_poll': 0.0,
}
_watch_caps = {'t': 0.0, 'langs_ok': False, 'langs_err': ''}
_adb_cache = {'t': 0.0, 'serial': '', 'reason': '尚未检查'}


def _clean_watch_keywords(raw):
    if isinstance(raw, str):
        raw = re.split(r'[\n,，、;；]+', raw)
    out = []
    for item in raw or []:
        s = re.sub(r'\s+', '', str(item))[:30]
        if s and s not in out:
            out.append(s)
    return out[:40]


def _adb_device(force=False):
    now = time.time()
    if not force and now - _adb_cache['t'] < 8:
        return _adb_cache['serial'], _adb_cache['reason']
    serial, reason = '', ''
    try:
        r = subprocess.run(['adb', 'devices'], capture_output=True, text=True, timeout=10)
        lines = r.stdout.splitlines()[1:]
        for line in lines:
            parts = line.split()
            if len(parts) >= 2 and parts[1] == 'device':
                serial = parts[0]
                break
        if not serial:
            if any('unauthorized' in x for x in lines):
                reason = '手机还没允许 USB/无线调试授权'
            else:
                reason = 'ADB 没有已连接的手机'
    except FileNotFoundError:
        reason = '找不到 adb 命令'
    except subprocess.TimeoutExpired:
        reason = 'adb devices 超时'
    except Exception as e:
        reason = 'ADB 错误：' + str(e)[:80]
    _adb_cache.update(t=now, serial=serial, reason=reason)
    return serial, reason


def _watch_runtime(force=False):
    if Image is None:
        return {'available': False, 'reason': '缺少 Pillow（PIL）图像库', 'serial': ''}
    if not shutil.which('adb'):
        return {'available': False, 'reason': '找不到 adb 命令', 'serial': ''}
    if not shutil.which('tesseract'):
        return {'available': False, 'reason': '找不到 tesseract OCR', 'serial': ''}
    now = time.time()
    if force or now - _watch_caps['t'] > 60:
        ok, err = False, ''
        try:
            r = subprocess.run(['tesseract', '--list-langs'], capture_output=True,
                               text=True, timeout=10)
            langs = (r.stdout or '') + (r.stderr or '')
            if 'chi_sim' in langs:
                ok = True
            else:
                err = 'tesseract 缺少中文语言包（chi_sim）'
        except Exception as e:
            err = 'tesseract 检查失败：' + str(e)[:80]
        _watch_caps.update(t=now, langs_ok=ok, langs_err=err)
    if not _watch_caps['langs_ok']:
        return {'available': False, 'reason': _watch_caps['langs_err'], 'serial': ''}
    serial, reason = _adb_device(force=force)
    if not serial:
        return {'available': False, 'reason': reason or 'ADB 没连上', 'serial': ''}
    return {'available': True, 'reason': '', 'serial': serial}


def _adb_screenshot(serial):
    try:
        r = subprocess.run(['adb', '-s', serial, 'exec-out', 'screencap', '-p'],
                           capture_output=True, timeout=15)
    except subprocess.TimeoutExpired:
        raise RuntimeError('ADB 截屏超时')
    except FileNotFoundError:
        raise RuntimeError('找不到 adb 命令')
    if r.returncode != 0 or not r.stdout.startswith(b'\x89PNG'):
        err = (r.stderr or b'').decode('utf-8', 'ignore').strip()[:120]
        raise RuntimeError('ADB 截屏失败' + (('：' + err) if err else ''))
    return r.stdout


def _ocr_text(png_bytes):
    if Image is None:
        raise RuntimeError('缺少 Pillow（PIL）图像库')
    im = Image.open(io.BytesIO(png_bytes)).convert('L')
    im = ImageOps.autocontrast(im)
    if max(im.size) > WATCH_MAX_DIM:
        im.thumbnail((WATCH_MAX_DIM, WATCH_MAX_DIM))
    with tempfile.NamedTemporaryFile(prefix='gr-ocr-', suffix='.png', delete=False) as f:
        path = f.name
        im.save(f, format='PNG')
    try:
        env = dict(os.environ)
        env['OMP_THREAD_LIMIT'] = '2'
        r = subprocess.run(
            ['tesseract', path, 'stdout', '-l', 'chi_sim', '--psm', '6'],
            capture_output=True, text=True, timeout=20, env=env)
        if r.returncode != 0:
            raise RuntimeError('OCR 失败：' + (r.stderr or '').strip()[:100])
        return r.stdout or ''
    except subprocess.TimeoutExpired:
        raise RuntimeError('OCR 超时')
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def _watch_counts(text, keywords):
    compact = re.sub(r'\s+', '', text or '')
    return {kw: compact.count(kw) for kw in keywords}


def _watch_set(session, **fields):
    with _watch_lock:
        if _watch.get('session') != session:
            return
        _watch.update(fields)


def _watch_loop(session, keywords, stop_evt):
    try:
        rt = _watch_runtime(force=True)
        if not rt.get('available'):
            raise RuntimeError(rt.get('reason') or '检测环境不可用')
        serial = rt.get('serial')
        _watch_set(session, state='starting', message='正在启动检测（ADB 截屏）…')
        base_png = _adb_screenshot(serial)
        base_text = _ocr_text(base_png)
        base_counts = _watch_counts(base_text, keywords)
        _watch_set(session, state='watching', message='检测中：完成收集后自动继续')
        started = time.time()
        while not stop_evt.is_set():
            now = time.time()
            if now - started > WATCH_TIMEOUT:
                _watch_set(session, state='timeout', active=False,
                           message='检测超时，请手动点“已收集，继续”')
                return
            with _watch_lock:
                last_poll = _watch.get('last_poll') or 0.0
                same = _watch.get('session') == session
            if not same:
                return
            if now - last_poll > WATCH_STALE:
                _watch_set(session, state='stopped', active=False,
                           message='页面已不再轮询，检测已停止')
                return
            png = _adb_screenshot(serial)
            if stop_evt.is_set():
                return
            text = _ocr_text(png)
            if stop_evt.is_set():
                return
            counts = _watch_counts(text, keywords)
            hit = ''
            for kw in keywords:
                if counts.get(kw, 0) > base_counts.get(kw, 0):
                    hit = kw
                    break
            if hit:
                _watch_set(session, state='done', active=False,
                           keyword=hit, message='检测到：' + hit)
                return
            # capture+OCR itself takes >1s, no extra sleep needed
        _watch_set(session, state='stopped', active=False, message='检测已停止')
    except Exception as e:
        _watch_set(session, state='error', active=False, message=str(e)[:200])


def api_watch_available():
    rt = _watch_runtime(force=False)
    return {'available': bool(rt.get('available')), 'reason': rt.get('reason') or ''}


def api_watch_start(body):
    body = body if isinstance(body, dict) else {}
    session = re.sub(r'[^0-9A-Za-z_-]', '', str(body.get('session') or ''))[:80]
    if not session:
        session = 'w' + uuid.uuid4().hex[:16]
    keywords = _clean_watch_keywords(body.get('keywords')) or list(DEFAULT_WATCH_KEYWORDS)
    now = time.time()
    with _watch_lock:
        old = _watch.get('stop')
        if old:
            old.set()
        ev = threading.Event()
        _watch.update(session=session, stop=ev, active=True, state='starting',
                      message='正在启动检测…', keyword='', started=now, last_poll=now)
        t = threading.Thread(target=_watch_loop, args=(session, keywords, ev), daemon=True)
        _watch['thread'] = t
        t.start()
    return {'session': session, 'active': True, 'keywords': keywords}


def api_watch_status(session):
    with _watch_lock:
        if not session or _watch.get('session') != session:
            return {'active': False, 'state': 'stale', 'message': '检测会话已结束'}
        _watch['last_poll'] = time.time()
        return {
            'active': bool(_watch.get('active')),
            'state': _watch.get('state') or 'idle',
            'message': _watch.get('message') or '',
            'keyword': _watch.get('keyword') or '',
            'elapsed': int(time.time() - (_watch.get('started') or time.time())),
        }


def api_watch_stop(session):
    with _watch_lock:
        if session and _watch.get('session') != session:
            return {'stopped': False}
        ev = _watch.get('stop')
        if ev:
            ev.set()
        _watch.update(active=False, state='stopped', message='检测已停止')
        return {'stopped': True}


# ---------------------------------------------------------------- HTTP handler

class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, fmt, *args):
        return

    def send_json(self, obj, status=200, cache=False):
        body = json.dumps(obj, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store' if not cache else 'public, max-age=60')
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)
        try:
            if path == '/api/play':
                serve_proxy(self, qs)
                return
            if path == '/api/dyplay':
                serve_dy_proxy(self, qs)
                return
            if path.startswith('/api/'):
                data = self.route_api(path, qs)
                self.send_json({'ok': True, **data})
                return
            self.serve_static(path)
        except BiliError as e:
            # An API request failed; for API send JSON, otherwise a plain error.
            if path.startswith('/api/'):
                self.send_json({'ok': False, 'code': str(e.code), 'message': e.message})
            else:
                self.send_error(500, e.message)
        except BrokenPipeError:
            pass
        except Exception:
            traceback.print_exc()
            if path.startswith('/api/'):
                self.send_json({'ok': False, 'code': 'internal', 'message': '本地服务内部错误'})
            else:
                self.send_error(500, 'internal error')

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        try:
            if path == '/api/watch/start':
                try:
                    length = int(self.headers.get('Content-Length') or 0)
                except ValueError:
                    length = 0
                if length > 100000:
                    self.send_json({'ok': False, 'code': 'bad_request', 'message': '请求过大'})
                    return
                raw = self.rfile.read(length) if length > 0 else b'{}'
                try:
                    body = json.loads(raw.decode('utf-8'))
                except Exception:
                    body = {}
                data = api_watch_start(body)
                self.send_json({'ok': True, **data})
                return
            if path == '/api/watch/stop':
                try:
                    length = int(self.headers.get('Content-Length') or 0)
                except ValueError:
                    length = 0
                raw = self.rfile.read(length) if length > 0 else b'{}'
                try:
                    body = json.loads(raw.decode('utf-8'))
                except Exception:
                    body = {}
                self.send_json({'ok': True, **api_watch_stop(body.get('session') or '')})
                return
            if path in ('/api/login/start', '/api/login/cancel', '/api/douyin/verify/start', '/api/douyin/verify/stop'):
                try:
                    length = int(self.headers.get('Content-Length') or 0)
                except ValueError:
                    length = 0
                raw = self.rfile.read(length) if length > 0 else b'{}'
                try:
                    body = json.loads(raw.decode('utf-8'))
                except Exception:
                    body = {}
                try:
                    if path == '/api/login/start':
                        self.send_json({'ok': True, **api_login_start(body)})
                    elif path == '/api/login/cancel':
                        self.send_json({'ok': True, **api_login_cancel(body)})
                    elif path == '/api/douyin/verify/start':
                        self.send_json({'ok': True, **api_douyin_verify_start(body)})
                    else:
                        self.send_json({'ok': True, **api_douyin_verify_stop()})
                except BiliError as e:
                    self.send_json({'ok': False, 'code': str(e.code), 'message': e.message})
                return
            if path == '/api/feedback':
                try:
                    length = int(self.headers.get('Content-Length') or 0)
                except ValueError:
                    length = 0
                if length > 200000:
                    self.send_json({'ok': False, 'code': 'bad_request', 'message': '请求过大'})
                    return
                raw = self.rfile.read(length) if length > 0 else b'{}'
                try:
                    body = json.loads(raw.decode('utf-8'))
                except Exception:
                    body = {}
                self.send_json({'ok': True, **api_feedback(body)})
                return
            self.send_error(404, 'not found')
        except BrokenPipeError:
            pass
        except Exception:
            traceback.print_exc()
            self.send_json({'ok': False, 'code': 'internal', 'message': '本地服务内部错误'})

    def serve_static(self, path):
        entry = STATIC_FILES.get(path)
        if not entry:
            self.send_error(404, 'not found')
            return
        filename, ctype, long_cache = entry
        full = os.path.join(ROOT, filename)
        if not os.path.isfile(full):
            self.send_error(404, 'not found')
            return
        with open(full, 'rb') as f:
            body = f.read()
        self.send_response(200)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'public, max-age=86400' if long_cache else 'no-cache')
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def route_api(self, path, qs):
        if path == '/api/health':
            return {'service': 'guiderun', 'version': APP_VERSION, 'time': int(time.time())}
        if path == '/api/config':
            return {'version': APP_VERSION, 'repo': _cfg_value('feedback', 'repo'),
                    'update_configured': bool(os.environ.get('GUIRUN_UPDATE_URL') or _cfg_value('update', 'url'))}
        if path == '/api/update/check':
            return api_update_check()
        if path == '/api/douyin':
            return api_douyin_parse((qs.get('url') or [''])[0])
        if path == '/api/douyin/search':
            q = (qs.get('q') or [''])[0]
            cur = (qs.get('cursor') or ['0'])[0]
            first = None
            try:
                first = api_douyin_search(q, cur)
            except BiliError as e:
                if e.code not in ('dy_2483', 'dy_verify', 'dy_http'):
                    raise
            if first and first.get('items'):
                return first
            # 空结果 = 多半撞 verify_check，改走浏览器模式（复用「抖音验证」窗口）
            return api_douyin_search_browser(q, cur)
        if path == '/api/douyin/user':
            sec = (qs.get('sec_uid') or [''])[0]
            cur = (qs.get('cursor') or ['0'])[0]
            mode = (qs.get('mode') or ['auto'])[0]
            if mode == 'browser':
                return api_douyin_user_browser(sec, cur)
            try:
                return api_douyin_user(sec, cur)
            except BiliError as e:
                if e.code in ('dy_http', 'network', 'json'):
                    return api_douyin_user_browser(sec, cur)
                raise
        if path == '/api/douyin/verify/status':
            return api_douyin_verify_status()
        if path == '/api/douyin/verify/probe':
            return api_douyin_verify_probe()
        if path == '/api/login/status':
            return api_login_status((qs.get('platform') or [''])[0])
        if path == '/api/login/check':
            force = (qs.get('refresh') or ['0'])[0] in ('1', 'true', 'yes')
            return api_login_check(force)
        if path == '/api/search':
            kind = (qs.get('type') or ['user'])[0]
            query = (qs.get('q') or [''])[0]
            page = int((qs.get('page') or ['1'])[0] or 1)
            platform = (qs.get('platform') or ['bilibili'])[0]
            return api_search(kind, query, page, platform)
        if path == '/api/up':
            mid = (qs.get('mid') or [''])[0]
            page = int((qs.get('page') or ['1'])[0] or 1)
            order = (qs.get('order') or ['pubdate'])[0]
            return api_up(mid, page, order, (qs.get('uname') or [''])[0])
        if path == '/api/up/collections':
            return api_up_collections((qs.get('mid') or [''])[0])
        if path == '/api/up/season':
            return api_season_archives((qs.get('mid') or [''])[0], (qs.get('season_id') or ['0'])[0],
                                       int((qs.get('page') or ['1'])[0] or 1))
        if path == '/api/up/series':
            return api_series_archives((qs.get('mid') or [''])[0], (qs.get('series_id') or ['0'])[0],
                                       int((qs.get('page') or ['1'])[0] or 1))
        if path == '/api/seasons':
            mid = (qs.get('mid') or [''])[0]
            page = int((qs.get('page') or ['1'])[0] or 1)
            return api_seasons(mid, page)
        if path == '/api/collection':
            mid = (qs.get('mid') or [''])[0]
            kind = (qs.get('kind') or ['season'])[0]
            cid = (qs.get('id') or [''])[0]
            page = int((qs.get('page') or ['1'])[0] or 1)
            return api_collection(mid, kind, cid, page)
        if path == '/api/video':
            return fetch_video(bvid=(qs.get('bvid') or [''])[0] or None,
                               aid=(qs.get('aid') or [''])[0] or None)
        if path == '/api/nodes':
            bvid = (qs.get('bvid') or [''])[0]
            cid = (qs.get('cid') or [''])[0] or None
            page = int((qs.get('page') or ['1'])[0] or 1)
            if not bvid:
                raise BiliError('bad_request', '缺少 bvid')
            return api_nodes(bvid, cid, page)
        if path == '/api/watch/available':
            return api_watch_available()
        if path == '/api/watch/status':
            return api_watch_status((qs.get('session') or [''])[0])
        raise BiliError('notfound', '接口不存在')


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else PORT
    httpd = Server((HOST, port), Handler)
    print('GuideRun: http://%s:%d/' % (HOST, port), flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == '__main__':
    main()
