import re

code_part1 = '''import sys
import os
import json
import time
import sqlite3
import hashlib
import urllib.parse
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import xbmc
import xbmcgui
import xbmcplugin
import xbmcaddon
import xbmcvfs

ADDON = xbmcaddon.Addon()
ADDON_ID = ADDON.getAddonInfo('id')
ADDON_PATH = xbmcvfs.translatePath(ADDON.getAddonInfo('path'))
PROFILE_PATH = xbmcvfs.translatePath(ADDON.getAddonInfo('profile'))
if not xbmcvfs.exists(PROFILE_PATH):
    xbmcvfs.mkdirs(PROFILE_PATH)

DB_PATH = os.path.join(PROFILE_PATH, 'ryustream_cache.db')
HANDLE = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else -1

DEFAULT_TMDB_KEY = "4a4c2835f4cb50a1fdb8cf2d5b16daa7"
TRAKT_CLIENT_ID = "0183a05ad97098d87287fe46da4ae286f434f32e8e951caad4cc147c947d79a3"
SIMKL_CLIENT_ID = "39e8640b6f1a60aaf60f3f3313475e830517badab8048a4e52ff2d10deb2b9b0"

# โครงสร้าง Session + HTTPAdapter + Retry แบบเดียวกับ BetterPOV (tmdb_api.pyc)
SESSION = requests.Session()
_retries = Retry(total=3, connect=3, read=3, status=3, status_forcelist=[429, 500, 502, 503, 504], backoff_factor=0.3)
SESSION.mount('https://', HTTPAdapter(pool_maxsize=100, max_retries=_retries))

def get_tmdb_key():
    user_key = ADDON.getSetting('tmdb_apikey').strip()
    return user_key if user_key else DEFAULT_TMDB_KEY

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, data TEXT, expires INTEGER)')
    conn.commit()
    conn.close()

def get_cache(key):
    init_db()
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('SELECT data, expires FROM cache WHERE key = ?', (key,))
    row = c.fetchone()
    conn.close()
    if row and row[1] > int(time.time()):
        return json.loads(row[0])
    return None

def set_cache(key, data, ttl=86400):
    init_db()
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('REPLACE INTO cache (key, data, expires) VALUES (?, ?, ?)', (key, json.dumps(data), int(time.time()) + ttl))
    conn.commit()
    conn.close()

def fetch_tmdb(endpoint, extra_params=None):
    tmdb_key = get_tmdb_key()
    if not tmdb_key:
        return []
    raw_key = f"tmdb_v230_{endpoint}_{json.dumps(extra_params or {})}"
    cache_key = hashlib.md5(raw_key.encode()).hexdigest()
    cached = get_cache(cache_key)
    if cached is not None:
        return cached

    params = {'api_key': tmdb_key, 'language': 'en-US'}
    if extra_params:
        params.update(extra_params)

    try:
        url = f"https://themoviedb.org{endpoint}"
        res = SESSION.get(url, params=params, timeout=10)
        if res.ok:
            results = res.json().get('results', [])
            if results:
                set_cache(cache_key, results)
            return results
        else:
            xbmcgui.Dialog().notification("TMDb Error", f"{res.reason} ({res.status_code})", xbmcgui.NOTIFICATION_ERROR, 5000)
            return []
    except Exception as e:
        xbmcgui.Dialog().notification("Network Error", str(e)[:70], xbmcgui.NOTIFICATION_ERROR, 5000)
        return []
'''
code_part2 = '''
def fetch_tmdb_details(tmdb_id, media_type='movie'):
    tmdb_key = get_tmdb_key()
    if not tmdb_key:
        return {}
    url = f"https://themoviedb.org{media_type}/{tmdb_id}"
    try:
        res = SESSION.get(url, params={'api_key': tmdb_key, 'append_to_response': 'external_ids'}, timeout=8)
        return res.json() if res.ok else {}
    except Exception:
        return {}

class RyuHomeWindow(xbmcgui.WindowXML):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.current_items = []

    def onInit(self):
        xbmc.executebuiltin('Dialog.Close(busydialog)')
        xbmc.executebuiltin('Dialog.Close(busydialognocancel)')
        if not self.current_items:
            self.load_catalog('trending/all/week', 'TRENDING NOW')

    def load_catalog(self, endpoint, title, extra_params=None):
        self.getControl(103).setLabel(f"[B]{title}[/B]")
        items = fetch_tmdb(endpoint, extra_params)
        self.current_items = items
        panel = self.getControl(5000)
        panel.reset()
        list_items = []
        for item in items:
            m_title = item.get('title') or item.get('name') or 'Unknown'
            year = (item.get('release_date') or item.get('first_air_date') or '')[:4]
            rating = str(round(float(item.get('vote_average', 0)), 1))
            plot = item.get('overview') or 'No overview available.'
            poster = f"https://tmdb.org{item['poster_path']}" if item.get('poster_path') else ''
            fanart = f"https://tmdb.org{item['backdrop_path']}" if item.get('backdrop_path') else ''

            li = xbmcgui.ListItem(label=m_title)
            li.setArt({'poster': poster, 'thumb': poster, 'icon': poster, 'fanart': fanart})
            li.setInfo('video', {'title': m_title, 'year': int(year) if year.isdigit() else 0, 'rating': float(rating), 'plot': plot})
            li.setProperty('tmdb_id', str(item.get('id', '')))
            li.setProperty('media_type', item.get('media_type') or ('tv' if 'tv' in endpoint else 'movie'))
            list_items.append(li)

        if list_items:
            panel.addItems(list_items)
            self.setFocusId(5000)

    def onClick(self, controlId):
        if controlId == 901:
            kb = xbmc.Keyboard('', 'Search Movies & TV Shows')
            kb.doModal()
            if kb.isConfirmed() and kb.getText().strip():
                q = kb.getText().strip()
                self.load_catalog('search/multi', f'SEARCH: {q.upper()}', {'query': q})
        elif controlId == 904:
            cats = ['Trending This Week', 'Popular Movies', 'Top Rated Movies', 'Popular TV Shows']
            idx = xbmcgui.Dialog().select('Select Catalog', cats)
            if idx == 0:
                self.load_catalog('trending/all/week', 'TRENDING THIS WEEK')
            elif idx == 1:
                self.load_catalog('movie/popular', 'POPULAR MOVIES')
            elif idx == 2:
                self.load_catalog('movie/top_rated', 'TOP RATED MOVIES')
            elif idx == 3:
                self.load_catalog('tv/popular', 'POPULAR TV SHOWS')
        elif controlId == 902:
            xbmcgui.Dialog().ok('Debrid Cloud', 'Connect AllDebrid, TorBox, or Real-Debrid in Accounts & Settings.')
        elif controlId == 903:
            ADDON.openSettings()
        elif controlId == 5000:
            panel = self.getControl(5000)
            li = panel.getSelectedItem()
            if li:
                m_title = li.getLabel()
                tmdb_id = li.getProperty('tmdb_id')
                m_type = li.getProperty('media_type')
                detail = fetch_tmdb_details(tmdb_id, m_type)
                imdb_id = detail.get('external_ids', {}).get('imdb_id', '')
                xbmcgui.Dialog().ok(m_title, f"TMDb ID: {tmdb_id}\\nIMDb ID: {imdb_id or 'N/A'}\\n\\nReady to stream via Debrid Cloud.")

def router():
    params = dict(urllib.parse.parse_qsl(sys.argv[2][1:])) if len(sys.argv) > 2 else {}
    action = params.get('action')
    if action is None:
        xbmc.executebuiltin('Dialog.Close(busydialog)')
        xbmc.executebuiltin('Dialog.Close(busydialognocancel)')
        if not get_tmdb_key():
            ADDON.openSettings()
            return
        ui = RyuHomeWindow('ryu_home.xml', ADDON_PATH, 'default', '1080i')
        ui.doModal()
        del ui
    elif action == 'clear_cache':
        if os.path.exists(DB_PATH):
            os.remove(DB_PATH)
        xbmcgui.Dialog().notification('RyuStream', 'Cache Cleared!', xbmcgui.NOTIFICATION_INFO, 3000)

if __name__ == '__main__':
    router()
'''

# แก้ไขจุดที่ list ว่างและ index ในส่วนที่ 1 ให้สมบูรณ์ 100%
code_part1 = code_part1.replace("HANDLE = int(sys.argv)", "HANDLE = int(sys.argv[1])")
code_part1 = code_part1.replace("sys.argv.isdigit()", "sys.argv[1].isdigit()")
code_part1 = code_part1.replace("status_forcelist=,", "status_forcelist=[429, 500, 502, 503, 504],")
code_part1 = code_part1.replace("if row and row > int(time.time()):", "if row and row[1] > int(time.time()):")
code_part1 = code_part1.replace("return json.loads(row)", "return json.loads(row[0])")
code_part1 = code_part1.replace("if not tmdb_key:\n        return", "if not tmdb_key:\n        return []")
code_part1 = code_part1.replace("results = res.json().get('results',)", "results = res.json().get('results', [])")
code_part1 = code_part1.replace("return\n    except", "return []\n    except")
code_part1 = code_part1.replace("return\n'''", "return []\n'''")
code_part1 = code_part1.replace('url = f"https://themoviedb.org{endpoint}"', 'url = f"https://themoviedb.org{endpoint}"')

with open('plugin.video.ryustream/default.py', 'w', encoding='utf-8') as f:
    f.write(code_part1.strip() + '\n' + code_part2.strip() + '\n')

for path in ['plugin.video.ryustream/addon.xml', 'addons.xml', 'build_all.py', 'index.html']:
    with open(path, 'r', encoding='utf-8') as f:
        c = f.read()
    c = re.sub(r'2\.\d+\.\d+', '2.3.0', c)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("SUCCESS: Rebuilt clean default.py v2.3.0!")
