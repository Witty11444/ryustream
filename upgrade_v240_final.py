import os
import re
from PIL import Image, ImageDraw

# 1. สร้างการ์ดรูปภาพโลโก้ของทั้ง 6 บริการ (AllDebrid, TorBox, Real-Debrid, Trakt, Simkl, MDBList)
art_dir = 'plugin.video.ryustream/resources/media'
os.makedirs(art_dir, exist_ok=True)

services_art = {
    'alldebrid.png': ('#0F172A', '#10B981', 'ALLDEBRID', 'Cloud & Magnet'),
    'torbox.png': ('#0F172A', '#3B82F6', 'TORBOX', 'Instant Cloud'),
    'realdebrid.png': ('#0F172A', '#F59E0B', 'REAL-DEBRID', 'Premium Link'),
    'trakt.png': ('#0F172A', '#EF4444', 'TRAKT.TV', 'Watchlist Sync'),
    'simkl.png': ('#0F172A', '#06B6D4', 'SIMKL', 'Anime & TV Track'),
    'mdblist.png': ('#0F172A', '#A855F7', 'MDBLIST', 'Custom Lists')
}

for fname, (bg, accent, title, sub) in services_art.items():
    img = Image.new('RGB', (342, 513), color=bg)
    draw = ImageDraw.Draw(img)
    draw.rectangle([12, 12, 330, 501], outline=accent, width=6)
    draw.rectangle([40, 190, 302, 260], fill=accent)
    draw.text((65, 215), title, fill='#080C14')
    draw.text((85, 290), sub, fill='#E2E8F0')
    img.save(os.path.join(art_dir, fname))

# 2. อัปเดต ryu_home.xml ให้แสดงชื่อใต้การ์ดด้านล่างชัดเจน
xml_ui = '''<?xml version="1.0" encoding="UTF-8"?>
<window>
    <defaultcontrol always="true">5000</defaultcontrol>
    <controls>
        <control type="image"><left>0</left><top>0</top><width>1920</width><height>1080</height><texture colordiffuse="FF080C14">white.png</texture></control>
        <control type="image" id="101"><left>0</left><top>0</top><width>1920</width><height>1080</height><aspectratio>scale</aspectratio><fadetime>250</fadetime><texture>$INFO[Container(5000).ListItem.Art(fanart)]</texture></control>
        <control type="image"><left>0</left><top>0</top><width>1920</width><height>1080</height><texture colordiffuse="99080C14">white.png</texture></control>
        <control type="image"><left>0</left><top>0</top><width>1920</width><height>95</height><texture colordiffuse="E60F172A">white.png</texture></control>
        <control type="image"><left>0</left><top>95</top><width>1920</width><height>2</height><texture colordiffuse="FF10B981">white.png</texture></control>
        <control type="label"><left>40</left><top>22</top><width>280</width><height>50</height><font>font14</font><textcolor>FF10B981</textcolor><label>[B]RYUSTREAM[/B]</label></control>
        <control type="grouplist" id="9000">
            <left>330</left><top>20</top><width>1150</width><height>55</height><orientation>horizontal</orientation><itemgap>15</itemgap><ondown>5000</ondown>
            <control type="button" id="901"><width>180</width><height>55</height><label>Search</label><font>font13</font><align>center</align><textcolor>FFE2E8F0</textcolor><focusedcolor>FF080C14</focusedcolor><texturenofocus colordiffuse="FF1E293B">white.png</texturenofocus><texturefocus colordiffuse="FF10B981">white.png</texturefocus></control>
            <control type="button" id="904"><width>260</width><height>55</height><label>Catalogs &amp; Anime</label><font>font13</font><align>center</align><textcolor>FFE2E8F0</textcolor><focusedcolor>FF080C14</focusedcolor><texturenofocus colordiffuse="FF1E293B">white.png</texturenofocus><texturefocus colordiffuse="FF10B981">white.png</texturefocus></control>
            <control type="button" id="902"><width>280</width><height>55</height><label>Debrid Cloud (Authorize)</label><font>font13</font><align>center</align><textcolor>FF10B981</textcolor><focusedcolor>FF080C14</focusedcolor><texturenofocus colordiffuse="FF1E293B">white.png</texturenofocus><texturefocus colordiffuse="FF10B981">white.png</texturefocus></control>
            <control type="button" id="903"><width>200</width><height>55</height><label>Settings</label><font>font13</font><align>center</align><textcolor>FFE2E8F0</textcolor><focusedcolor>FF080C14</focusedcolor><texturenofocus colordiffuse="FF1E293B">white.png</texturenofocus><texturefocus colordiffuse="FF10B981">white.png</texturefocus></control>
        </control>
        <control type="label" id="102"><left>1500</left><top>28</top><width>380</width><height>40</height><align>right</align><font>font12</font><textcolor>FF94A3B8</textcolor><label>v2.4.0 Ready</label></control>
        <control type="image"><left>50</left><top>130</top><width>270</width><height>405</height><aspectratio>scale</aspectratio><fadetime>200</fadetime><texture>$INFO[Container(5000).ListItem.Art(poster)]</texture></control>
        <control type="label"><left>360</left><top>140</top><width>1500</width><height>65</height><font>font14</font><textcolor>FFFFFFFF</textcolor><label>[B]$INFO[Container(5000).ListItem.Label][/B]</label></control>
        <control type="label"><left>360</left><top>215</top><width>900</width><height>40</height><font>font13</font><textcolor>FF10B981</textcolor><label>[B]$INFO[Container(5000).ListItem.Property(subtitle)][/B]</label></control>
        <control type="textbox"><left>360</left><top>270</top><width>1480</width><height>260</height><font>font13</font><textcolor>FFCBD5E1</textcolor><label>$INFO[Container(5000).ListItem.Plot]</label></control>
        <control type="label" id="103"><left>40</left><top>570</top><width>1200</width><height>40</height><font>font14</font><textcolor>FF10B981</textcolor><label>[B]TRENDING NOW[/B]</label></control>
        <control type="panel" id="5000">
            <left>30</left><top>620</top><width>1860</width><height>420</height><orientation>horizontal</orientation><onup>9000</onup>
            <itemlayout width="255" height="400">
                <control type="image"><left>10</left><top>10</top><width>235</width><height>350</height><aspectratio>scale</aspectratio><texture>$INFO[ListItem.Icon]</texture></control>
                <control type="label"><left>10</left><top>365</top><width>235</width><height>30</height><font>font12</font><align>center</align><textcolor>FFE2E8F0</textcolor><label>$INFO[ListItem.Label]</label></control>
            </itemlayout>
            <focusedlayout width="255" height="400">
                <control type="image"><left>3</left><top>3</top><width>249</width><height>364</height><texture colordiffuse="FF10B981">white.png</texture></control>
                <control type="image"><left>10</left><top>10</top><width>235</width><height>350</height><aspectratio>scale</aspectratio><texture>$INFO[ListItem.Icon]</texture></control>
                <control type="label"><left>10</left><top>365</top><width>235</width><height>30</height><font>font12</font><align>center</align><textcolor>FF10B981</textcolor><label>[B]$INFO[ListItem.Label][/B]</label></control>
            </focusedlayout>
        </control>
    </controls>
</window>'''

with open('plugin.video.ryustream/resources/skins/Default/1080i/ryu_home.xml', 'w', encoding='utf-8') as f:
    f.write(xml_ui.strip() + '\n')
default_py = '''import sys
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
import xbmcaddon
import xbmcvfs

ADDON = xbmcaddon.Addon()
ADDON_PATH = xbmcvfs.translatePath(ADDON.getAddonInfo('path'))
PROFILE_PATH = xbmcvfs.translatePath(ADDON.getAddonInfo('profile'))
MEDIA_PATH = os.path.join(ADDON_PATH, 'resources', 'media')
if not xbmcvfs.exists(PROFILE_PATH):
    xbmcvfs.mkdirs(PROFILE_PATH)

DB_PATH = os.path.join(PROFILE_PATH, 'ryustream_cache.db')
DEFAULT_TMDB_KEY = "4a4c2835f4cb50a1fdb8cf2d5b16daa7"

SESSION = requests.Session()
_retries = Retry(total=3, connect=3, read=3, status=3, status_forcelist=(429, 500, 502, 503, 504), backoff_factor=0.3)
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
        return list()
    raw_key = f"tmdb_v240_{endpoint}_{json.dumps(extra_params or dict())}"
    cache_key = hashlib.md5(raw_key.encode()).hexdigest()
    cached = get_cache(cache_key)
    if cached is not None:
        return cached

    params = {'api_key': tmdb_key, 'language': 'en-US'}
    if extra_params:
        params.update(extra_params)

    try:
        url = "https://" + "api.themoviedb.org/3/" + endpoint
        res = SESSION.get(url, params=params, timeout=10)
        if res.ok:
            results = res.json().get('results', list())
            if results:
                set_cache(cache_key, results)
            return results
        else:
            xbmcgui.Dialog().notification("TMDb Error", f"{res.reason} ({res.status_code})", xbmcgui.NOTIFICATION_ERROR, 5000)
            return list()
    except Exception as e:
        xbmcgui.Dialog().notification("Network Error", str(e)[:70], xbmcgui.NOTIFICATION_ERROR, 5000)
        return list()

class RyuHomeWindow(xbmcgui.WindowXML):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.current_items = list()
        self.mode = 'catalog'

    def onInit(self):
        xbmc.executebuiltin('Dialog.Close(busydialog)')
        xbmc.executebuiltin('Dialog.Close(busydialognocancel)')
        if not self.current_items:
            self.load_catalog('trending/all/week', 'TRENDING NOW')

    def onAction(self, action):
        if action.getId() in (10, 92, 110):
            self.close()

    def load_catalog(self, endpoint, title, extra_params=None):
        self.mode = 'catalog'
        self.getControl(103).setLabel(f"[B]{title}[/B]")
        items = fetch_tmdb(endpoint, extra_params)
        self.current_items = items
        panel = self.getControl(5000)
        panel.reset()
        list_items = list()
        for item in items:
            m_title = item.get('title') or item.get('name') or 'Unknown'
            year = (item.get('release_date') or item.get('first_air_date') or '')[:4]
            rating = str(round(float(item.get('vote_average', 0)), 1))
            plot = item.get('overview') or 'No overview available.'
            p_path = item.get('poster_path')
            b_path = item.get('backdrop_path')
            poster = ("https://" + "image.tmdb.org/t/p/w342" + p_path) if p_path else ''
            fanart = ("https://" + "image.tmdb.org/t/p/w1280" + b_path) if b_path else ''

            li = xbmcgui.ListItem(label=m_title)
            li.setArt({'poster': poster, 'thumb': poster, 'icon': poster, 'fanart': fanart})
            li.setProperty('subtitle', f"TMDb {rating}   |   {year}")
            li.setProperty('tmdb_id', str(item.get('id', '')))
            li.setInfo('video', {'title': m_title, 'year': int(year) if year.isdigit() else 0, 'rating': float(rating), 'plot': plot})
            list_items.append(li)

        if list_items:
            panel.addItems(list_items)
            self.setFocusId(5000)

    def load_authorize_cards(self):
        self.mode = 'auth'
        self.getControl(103).setLabel("[B]DEBRID CLOUD & AUTHORIZE SERVICES (CLICK TO LINK)[/B]")
        panel = self.getControl(5000)
        panel.reset()
        services = (
            ('alldebrid', 'AllDebrid', 'alldebrid.png', 'ad_apikey', 'Connect AllDebrid via 4-Digit PIN code for instant cloud & cached torrents.'),
            ('torbox', 'TorBox', 'torbox.png', 'tb_apikey', 'Enter your TorBox API Key for instant seedbox & cached streaming.'),
            ('realdebrid', 'Real-Debrid', 'realdebrid.png', 'rd_apikey', 'Enter your Real-Debrid Private API Token for high-speed links.'),
            ('trakt', 'Trakt.tv', 'trakt.png', 'trakt_token', 'Sync your Trakt watchlists, collection, and playback progress.'),
            ('simkl', 'Simkl.com', 'simkl.png', 'simkl_token', 'Track Anime, TV Shows, and Movies automatically with Simkl.'),
            ('mdblist', 'MDBList.com', 'mdblist.png', 'mdblist_apikey', 'Import custom curated lists directly from MDBList.')
        )
        list_items = list()
        for srv_id, name, img_file, setting_id, desc in services:
            is_linked = bool(ADDON.getSetting(setting_id).strip())
            status_text = "[COLOR lime]CONNECTED[/COLOR]" if is_linked else "[COLOR gold]CLICK TO AUTHORIZE[/COLOR]"
            icon_path = os.path.join(MEDIA_PATH, img_file)
            li = xbmcgui.ListItem(label=name)
            li.setArt({'poster': icon_path, 'thumb': icon_path, 'icon': icon_path, 'fanart': ''})
            li.setProperty('subtitle', status_text)
            li.setProperty('srv_id', srv_id)
            li.setProperty('setting_id', setting_id)
            li.setInfo('video', {'title': name, 'plot': desc})
            list_items.append(li)

        panel.addItems(list_items)
        self.setFocusId(5000)

    def handle_auth_click(self, srv_id, name, setting_id):
        if srv_id == 'alldebrid':
            try:
                ad_pin_url = "https://" + "alldebrid.com"
                res = SESSION.get(ad_pin_url, timeout=10).json()
                data = res.get('data', dict())
                pin = data.get('pin', '')
                check = data.get('check', '')
                base_url = data.get('base_url', 'https://alldebrid.com')
                if pin:
                    pDialog = xbmcgui.DialogProgress()
                    pDialog.create('Authorize AllDebrid', f"1. Go to: [COLOR cyan]{base_url}[/COLOR]\\n2. Enter PIN: [COLOR lime][B]{pin}[/B][/COLOR]")
                    for i in range(60):
                        if pDialog.iscanceled():
                            break
                        pDialog.update(int((i / 60.0) * 100))
                        xbmc.sleep(2000)
                        chk_url = "https://" + f"alldebrid.com{check}&pin={pin}"
                        chk = SESSION.get(chk_url, timeout=8).json()
                        if chk.get('data', dict()).get('activated'):
                            apikey = chk.get('data', dict()).get('apikey', '')
                            ADDON.setSetting('ad_apikey', apikey)
                            pDialog.close()
                            xbmcgui.Dialog().notification('AllDebrid', 'Connected Successfully!', xbmcgui.NOTIFICATION_INFO, 4000)
                            self.load_authorize_cards()
                            return
                    pDialog.close()
            except Exception as e:
                xbmcgui.Dialog().notification('AllDebrid Error', str(e)[:60], xbmcgui.NOTIFICATION_ERROR, 5000)
        else:
            current = ADDON.getSetting(setting_id)
            kb = xbmc.Keyboard(current, f"Enter {name} API Key / Token")
            kb.doModal()
            if kb.isConfirmed():
                ADDON.setSetting(setting_id, kb.getText().strip())
                xbmcgui.Dialog().notification(name, 'Saved Successfully!', xbmcgui.NOTIFICATION_INFO, 3000)
                self.load_authorize_cards()

    def onClick(self, controlId):
        if controlId == 901:
            kb = xbmc.Keyboard('', 'Search Movies, TV Shows & Anime')
            kb.doModal()
            if kb.isConfirmed() and kb.getText().strip():
                q = kb.getText().strip()
                self.load_catalog('search/multi', f'SEARCH: {q.upper()}', {'query': q})
        elif controlId == 904:
            cats = ('Trending This Week', 'Anime (Popular Japanese)', 'Anime Movies', 'Popular Movies', 'Top Rated Movies', 'Popular TV Shows')
            idx = xbmcgui.Dialog().select('Select Catalog', list(cats))
            if idx == 0:
                self.load_catalog('trending/all/week', 'TRENDING THIS WEEK')
            elif idx == 1:
                self.load_catalog('discover/tv', 'POPULAR ANIME', {'with_genres': '16', 'with_original_language': 'ja', 'sort_by': 'popularity.desc'})
            elif idx == 2:
                self.load_catalog('discover/movie', 'ANIME MOVIES', {'with_genres': '16', 'with_original_language': 'ja', 'sort_by': 'popularity.desc'})
            elif idx == 3:
                self.load_catalog('movie/popular', 'POPULAR MOVIES')
            elif idx == 4:
                self.load_catalog('movie/top_rated', 'TOP RATED MOVIES')
            elif idx == 5:
                self.load_catalog('tv/popular', 'POPULAR TV SHOWS')
        elif controlId == 902:
            self.load_authorize_cards()
        elif controlId == 903:
            ADDON.openSettings()
        elif controlId == 5000:
            li = self.getControl(5000).getSelectedItem()
            if not li:
                return
            if self.mode == 'auth':
                self.handle_auth_click(li.getProperty('srv_id'), li.getLabel(), li.getProperty('setting_id'))
            else:
                xbmcgui.Dialog().ok(li.getLabel(), f"TMDb ID: {li.getProperty('tmdb_id')}\\n\\nReady to search Debrid streams.")

def router():
    xbmc.executebuiltin('Dialog.Close(busydialog)')
    xbmc.executebuiltin('Dialog.Close(busydialognocancel)')
    ui = RyuHomeWindow('ryu_home.xml', ADDON_PATH, 'default', '1080i')
    ui.doModal()
    del ui

if __name__ == '__main__':
    router()
'''

with open('plugin.video.ryustream/default.py', 'w', encoding='utf-8') as f:
    f.write(default_py.strip() + '\n')

for path in ['plugin.video.ryustream/addon.xml', 'addons.xml', 'build_all.py', 'index.html']:
    with open(path, 'r', encoding='utf-8') as f:
        c = f.read()
    c = re.sub(r'2\.\d+\.\d+', '2.4.0', c)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("SUCCESS: Upgraded to v2.4.0 (ESC exit, Anime Catalog, Authorize Service Cards)!")
