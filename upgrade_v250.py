import os
import re

# 1. อัปเดตหน้าต่าง UI (ryu_home.xml) เพิ่มปุ่ม Exit สีแดงมุมขวาบน และปุ่ม Debrid Cloud (Authorize)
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
            <left>330</left><top>20</top><width>1350</width><height>55</height><orientation>horizontal</orientation><itemgap>12</itemgap><ondown>5000</ondown>
            <control type="button" id="901"><width>170</width><height>55</height><label>Search</label><font>font13</font><align>center</align><textcolor>FFE2E8F0</textcolor><focusedcolor>FF080C14</focusedcolor><texturenofocus colordiffuse="FF1E293B">white.png</texturenofocus><texturefocus colordiffuse="FF10B981">white.png</texturefocus></control>
            <control type="button" id="904"><width>250</width><height>55</height><label>Catalogs &amp; Anime</label><font>font13</font><align>center</align><textcolor>FFE2E8F0</textcolor><focusedcolor>FF080C14</focusedcolor><texturenofocus colordiffuse="FF1E293B">white.png</texturenofocus><texturefocus colordiffuse="FF10B981">white.png</texturefocus></control>
            <control type="button" id="902"><width>280</width><height>55</height><label>Debrid Cloud (Authorize)</label><font>font13</font><align>center</align><textcolor>FF10B981</textcolor><focusedcolor>FF080C14</focusedcolor><texturenofocus colordiffuse="FF1E293B">white.png</texturenofocus><texturefocus colordiffuse="FF10B981">white.png</texturefocus></control>
            <control type="button" id="903"><width>180</width><height>55</height><label>Settings</label><font>font13</font><align>center</align><textcolor>FFE2E8F0</textcolor><focusedcolor>FF080C14</focusedcolor><texturenofocus colordiffuse="FF1E293B">white.png</texturenofocus><texturefocus colordiffuse="FF10B981">white.png</texturefocus></control>
            <control type="button" id="909"><width>140</width><height>55</height><label>Exit</label><font>font13</font><align>center</align><textcolor>FFFCA5A5</textcolor><focusedcolor>FFFFFFFF</focusedcolor><texturenofocus colordiffuse="FF7F1D1D">white.png</texturenofocus><texturefocus colordiffuse="FFEF4444">white.png</texturefocus></control>
        </control>
        <control type="label" id="102"><left>1690</left><top>28</top><width>190</width><height>40</height><align>right</align><font>font12</font><textcolor>FF94A3B8</textcolor><label>v2.5.0</label></control>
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
RD_CLIENT_ID = "X245A4XAIBGVM"
TRAKT_CLIENT_ID = "0183a05ad97098d87287fe46da4ae286f434f32e8e951caad4cc147c947d79a3"
SIMKL_CLIENT_ID = "39e8640b6f1a60aaf60f3f3313475e830517badab8048a4e52ff2d10deb2b9b0"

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
    raw_key = f"tmdb_v250_{endpoint}_{json.dumps(extra_params or dict())}"
    cache_key = hashlib.md5(raw_key.encode()).hexdigest()
    cached = get_cache(cache_key)
    if cached is not None:
        return cached

    params = {'api_key': tmdb_key, 'language': 'en-US'}
    if extra_params:
        params.update(extra_params)

    try:
        url = "https://" + "api.themoviedb.org" + "/3/" + endpoint
        res = SESSION.get(url, params=params, timeout=10)
        if res.ok:
            results = res.json().get('results', list())
            if results:
                set_cache(cache_key, results)
            return results
        return list()
    except Exception:
        return list()

class QRAuthDialog(xbmcgui.WindowDialog):
    def __init__(self, title, qr_target_url, display_url, pin_code):
        super().__init__()
        self.cancelled = False
        white_tex = os.path.join(ADDON_PATH, 'resources', 'skins', 'Default', 'media', 'white.png')
        qr_img_url = "https://" + "qrserver.com" + "/v1/create-qr-code/?size=320x320&data=" + urllib.parse.quote(qr_target_url)

        self.addControl(xbmcgui.ControlImage(0, 0, 1280, 720, white_tex, colorDiffuse='CC000000'))
        self.addControl(xbmcgui.ControlImage(340, 80, 600, 560, white_tex, colorDiffuse='FF0F172A'))
        self.addControl(xbmcgui.ControlLabel(360, 100, 560, 40, f"[B]{title}[/B]", font='font14', textColor='FF10B981', alignment=2))
        self.addControl(xbmcgui.ControlLabel(360, 140, 560, 30, "Scan QR Code with your phone camera", font='font12', textColor='FFE2E8F0', alignment=2))
        self.addControl(xbmcgui.ControlImage(480, 180, 320, 320, qr_img_url))
        self.addControl(xbmcgui.ControlLabel(360, 515, 560, 30, f"URL: [COLOR cyan]{display_url}[/COLOR]", font='font12', textColor='FFFFFFFF', alignment=2))
        self.addControl(xbmcgui.ControlLabel(360, 545, 560, 35, f"PIN CODE: [COLOR lime][B]{pin_code}[/B][/COLOR]", font='font14', textColor='FFFFFFFF', alignment=2))
        self.addControl(xbmcgui.ControlLabel(360, 595, 560, 30, "Press ESC or Back to Cancel", font='font12', textColor='FF94A3B8', alignment=2))

    def onAction(self, action):
        if action.getId() in (10, 13, 92, 110, 122) or action.getButtonCode() in (27, 61467, 61448):
            self.cancelled = True
            self.close()

class RyuHomeWindow(xbmcgui.WindowXMLDialog):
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
        if action.getId() in (10, 13, 92, 110, 122) or action.getButtonCode() in (27, 61467, 61448):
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
            poster = ("https://" + "image.tmdb.org" + "/t/p/w342" + p_path) if p_path else ''
            fanart = ("https://" + "image.tmdb.org" + "/t/p/w1280" + b_path) if b_path else ''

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
        self.getControl(103).setLabel("[B]DEBRID CLOUD & AUTHORIZE SERVICES (CLICK TO SCAN QR CODE)[/B]")
        panel = self.getControl(5000)
        panel.reset()
        services = (
            ('alldebrid', 'AllDebrid', 'alldebrid.png', 'ad_apikey', 'Scan QR Code with your phone to authorize AllDebrid instantly.'),
            ('realdebrid', 'Real-Debrid', 'realdebrid.png', 'rd_apikey', 'Scan QR Code with your phone to authorize Real-Debrid instantly.'),
            ('trakt', 'Trakt.tv', 'trakt.png', 'trakt_token', 'Scan QR Code to link your Trakt watchlist & history.'),
            ('simkl', 'Simkl.com', 'simkl.png', 'simkl_token', 'Scan QR Code to sync Anime & TV tracking with Simkl.'),
            ('torbox', 'TorBox', 'torbox.png', 'tb_apikey', 'Enter your TorBox API Key for instant cloud streaming.'),
            ('mdblist', 'MDBList.com', 'mdblist.png', 'mdblist_apikey', 'Enter your MDBList API Key to load custom lists.')
        )
        list_items = list()
        for srv_id, name, img_file, setting_id, desc in services:
            is_linked = bool(ADDON.getSetting(setting_id).strip())
            status_text = "[COLOR lime]CONNECTED[/COLOR]" if is_linked else "[COLOR gold]CLICK TO SCAN QR[/COLOR]"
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
        try:
            if srv_id == 'alldebrid':
                url = "https://" + "alldebrid.com" + "/v4/pin/get?agent=RyuStream"
                res = SESSION.get(url, timeout=10).json()
                data = res.get('data', dict())
                pin = data.get('pin', '')
                check = data.get('check', '')
                user_url = data.get('user_url') or ("https://" + "alldebrid.com" + f"/pin/?pin={pin}")
                base_url = data.get('base_url') or ("https://" + "alldebrid.com" + "/pin")
                if not pin:
                    xbmcgui.Dialog().notification('AllDebrid', 'Failed to get PIN from server', xbmcgui.NOTIFICATION_ERROR, 4000)
                    return
                qr_dlg = QRAuthDialog('Authorize AllDebrid', user_url, base_url, pin)
                qr_dlg.show()
                for _ in range(60):
                    if qr_dlg.cancelled:
                        break
                    xbmc.sleep(2000)
                    chk_url = "https://" + "alldebrid.com" + f"/v4/pin/check?agent=RyuStream&check={check}&pin={pin}"
                    chk = SESSION.get(chk_url, timeout=8).json()
                    if chk.get('data', dict()).get('activated'):
                        ADDON.setSetting('ad_apikey', chk.get('data', dict()).get('apikey', ''))
                        qr_dlg.close()
                        xbmcgui.Dialog().notification('AllDebrid', 'Connected via QR Code!', xbmcgui.NOTIFICATION_INFO, 4000)
                        self.load_authorize_cards()
                        return
                qr_dlg.close()

            elif srv_id == 'realdebrid':
                url = "https://" + "real-debrid.com" + f"/oauth/v2/device/code?client_id={RD_CLIENT_ID}&new_credentials=yes"
                res = SESSION.get(url, timeout=10).json()
                dev_code = res.get('device_code', '')
                user_code = res.get('user_code', '')
                ver_url = res.get('verification_url') or ("https://" + "real-debrid.com" + "/device")
                direct_url = res.get('direct_verification_url') or ver_url
                if not dev_code:
                    return
                qr_dlg = QRAuthDialog('Authorize Real-Debrid', direct_url, ver_url, user_code)
                qr_dlg.show()
                for _ in range(60):
                    if qr_dlg.cancelled:
                        break
                    xbmc.sleep(2500)
                    cred_url = "https://" + "real-debrid.com" + f"/oauth/v2/device/credentials?client_id={RD_CLIENT_ID}&code={dev_code}"
                    cred_res = SESSION.get(cred_url, timeout=8)
                    if cred_res.status_code == 200:
                        creds = cred_res.json()
                        tok_url = "https://" + "real-debrid.com" + "/oauth/v2/token"
                        tok_data = {
                            'client_id': creds['client_id'],
                            'client_secret': creds['client_secret'],
                            'code': dev_code,
                            'grant_type': 'http://' + 'oauth.net/grant_type/device/1.0'
                        }
                        tok_res = SESSION.post(tok_url, data=tok_data, timeout=8).json()
                        if tok_res.get('access_token'):
                            ADDON.setSetting('rd_apikey', tok_res['access_token'])
                            qr_dlg.close()
                            xbmcgui.Dialog().notification('Real-Debrid', 'Connected via QR Code!', xbmcgui.NOTIFICATION_INFO, 4000)
                            self.load_authorize_cards()
                            return
                qr_dlg.close()

            elif srv_id == 'trakt':
                url = "https://" + "api.trakt.tv" + "/oauth/device/code"
                res = SESSION.post(url, json={'client_id': TRAKT_CLIENT_ID}, timeout=10).json()
                dev_code = res.get('device_code', '')
                user_code = res.get('user_code', '')
                ver_url = res.get('verification_url') or ("https://" + "trakt.tv" + "/activate")
                if not dev_code:
                    return
                qr_dlg = QRAuthDialog('Authorize Trakt.tv', f"{ver_url}?code={user_code}", ver_url, user_code)
                qr_dlg.show()
                for _ in range(60):
                    if qr_dlg.cancelled:
                        break
                    xbmc.sleep(3000)
                    tok_url = "https://" + "api.trakt.tv" + "/oauth/device/token"
                    tok_res = SESSION.post(tok_url, json={'code': dev_code, 'client_id': TRAKT_CLIENT_ID}, timeout=8)
                    if tok_res.status_code == 200:
                        ADDON.setSetting('trakt_token', tok_res.json().get('access_token', ''))
                        qr_dlg.close()
                        xbmcgui.Dialog().notification('Trakt.tv', 'Connected via QR Code!', xbmcgui.NOTIFICATION_INFO, 4000)
                        self.load_authorize_cards()
                        return
                qr_dlg.close()

            elif srv_id == 'simkl':
                url = "https://" + "simkl.com" + f"/oauth/pin?client_id={SIMKL_CLIENT_ID}"
                res = SESSION.get(url, timeout=10).json()
                user_code = res.get('user_code', '')
                ver_url = res.get('verification_url') or ("https://" + "simkl.com" + "/pin")
                if not user_code:
                    return
                qr_dlg = QRAuthDialog('Authorize Simkl', f"{ver_url}/{user_code}", ver_url, user_code)
                qr_dlg.show()
                for _ in range(60):
                    if qr_dlg.cancelled:
                        break
                    xbmc.sleep(3000)
                    chk_url = "https://" + "simkl.com" + f"/oauth/pin/{user_code}?client_id={SIMKL_CLIENT_ID}"
                    chk = SESSION.get(chk_url, timeout=8).json()
                    if chk.get('result') == 'OK' and chk.get('access_token'):
                        ADDON.setSetting('simkl_token', chk['access_token'])
                        qr_dlg.close()
                        xbmcgui.Dialog().notification('Simkl', 'Connected via QR Code!', xbmcgui.NOTIFICATION_INFO, 4000)
                        self.load_authorize_cards()
                        return
                qr_dlg.close()

            else:
                current = ADDON.getSetting(setting_id)
                kb = xbmc.Keyboard(current, f"Enter {name} API Key")
                kb.doModal()
                if kb.isConfirmed():
                    ADDON.setSetting(setting_id, kb.getText().strip())
                    xbmcgui.Dialog().notification(name, 'Saved Successfully!', xbmcgui.NOTIFICATION_INFO, 3000)
                    self.load_authorize_cards()
        except Exception as e:
            xbmcgui.Dialog().notification(f'{name} Error', str(e)[:60], xbmcgui.NOTIFICATION_ERROR, 5000)

    def onClick(self, controlId):
        if controlId == 909:
            self.close()
        elif controlId == 901:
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
                xbmcgui.Dialog().ok(li.getLabel(), f"TMDb ID: {li.getProperty('tmdb_id')}\n\nReady to search Debrid streams.")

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
    c = re.sub(r'2\.\d+\.\d+', '2.5.0', c)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("SUCCESS: Upgraded to v2.5.0 (QR Code + PIN Auth, Anime Catalog, ESC/Exit Button)!")
