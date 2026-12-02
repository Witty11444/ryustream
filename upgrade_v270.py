import os
import re
import io
import requests
from PIL import Image, ImageDraw

# 1. สร้างการ์ดบริการทั้ง 7 แบรนด์ (ดึงโลโก้จริงจากเว็บทางการมาวางบนการ์ดพรีเมียม)
art_dir = 'plugin.video.ryustream/resources/media'
os.makedirs(art_dir, exist_ok=True)

brands = {
    'alldebrid.png': ('alldebrid.com', '#10B981', 'ALLDEBRID', 'Cloud & Magnet'),
    'realdebrid.png': ('real-debrid.com', '#F59E0B', 'REAL-DEBRID', 'Premium Link'),
    'premiumize.png': ('premiumize.me', '#38BDF8', 'PREMIUMIZE', 'Cloud & Usenet'),
    'torbox.png': ('torbox.app', '#3B82F6', 'TORBOX', 'Instant Seedbox'),
    'trakt.png': ('trakt.tv', '#EF4444', 'TRAKT.TV', 'Watchlist Sync'),
    'simkl.png': ('simkl.com', '#06B6D4', 'SIMKL', 'Anime & TV Track'),
    'mdblist.png': ('mdblist.com', '#A855F7', 'MDBLIST', 'Custom Lists')
}

for fname, (domain, accent, title, sub) in brands.items():
    card = Image.new('RGBA', (342, 513), (15, 23, 42, 255))
    draw = ImageDraw.Draw(card)
    draw.rectangle((0, 0, 341, 512), outline=accent, width=6)
    draw.rectangle((25, 310, 317, 370), fill=accent)

    # ดึงโลโก้ความละเอียดสูงของแต่ละแบรนด์มาวางตรงกลางการ์ด
    logo_added = False
    try:
        logo_url = "https://" + "gstatic.com" + f"/faviconV2?client=SOCIAL&type=FAVICON&fallback_opts=TYPE,SIZE,URL&url=http://{domain}&size=256"
        r = requests.get(logo_url, timeout=6)
        if r.ok and len(r.content) > 200:
            logo = Image.open(io.BytesIO(r.content)).convert('RGBA')
            logo = logo.resize((150, 150), Image.Resampling.LANCZOS)
            # วาดวงกลมพื้นหลังสีเข้มรองรับโลโก้
            draw.ellipse((86, 95, 256, 265), fill=(30, 41, 59, 255), outline=accent, width=4)
            card.paste(logo, (96, 105), logo)
            logo_added = True
    except Exception:
        pass

    if not logo_added:
        draw.ellipse((96, 105, 246, 255), fill=accent)

    draw.text((75, 330), title, fill=(8, 12, 20, 255))
    draw.text((85, 395), sub, fill=(226, 232, 240, 255))
    card.convert('RGB').save(os.path.join(art_dir, fname))

# 2. อัปเดต ryu_home.xml (ตัด Settings ออก แล้วใส่ปุ่ม Quality Filter กดเลือกบนหน้าจอทันที)
xml_ui = '''<?xml version="1.0" encoding="UTF-8"?>
<window>
    <defaultcontrol always="true">5001</defaultcontrol>
    <controls>
        <control type="image"><left>0</left><top>0</top><width>1920</width><height>1080</height><texture colordiffuse="FF080C14">white.png</texture></control>
        <control type="image" id="101"><left>0</left><top>0</top><width>1920</width><height>1080</height><aspectratio>scale</aspectratio><fadetime>250</fadetime><texture>$INFO[Container.ListItem.Art(fanart)]</texture></control>
        <control type="image"><left>0</left><top>0</top><width>1920</width><height>1080</height><texture colordiffuse="99080C14">white.png</texture></control>
        <control type="image"><left>0</left><top>0</top><width>1920</width><height>90</height><texture colordiffuse="E60F172A">white.png</texture></control>
        <control type="image"><left>0</left><top>90</top><width>1920</width><height>2</height><texture colordiffuse="FF10B981">white.png</texture></control>
        <control type="label"><left>40</left><top>20</top><width>280</width><height>50</height><font>font14</font><textcolor>FF10B981</textcolor><label>[B]RYUSTREAM[/B]</label></control>
        <control type="grouplist" id="9000">
            <left>330</left><top>18</top><width>1350</width><height>54</height><orientation>horizontal</orientation><itemgap>12</itemgap><ondown>5001</ondown>
            <control type="button" id="901"><width>160</width><height>54</height><label>Search</label><font>font13</font><align>center</align><textcolor>FFE2E8F0</textcolor><focusedcolor>FF080C14</focusedcolor><texturenofocus colordiffuse="FF1E293B">white.png</texturenofocus><texturefocus colordiffuse="FF10B981">white.png</texturefocus></control>
            <control type="button" id="904"><width>240</width><height>54</height><label>Catalogs &amp; Anime</label><font>font13</font><align>center</align><textcolor>FFE2E8F0</textcolor><focusedcolor>FF080C14</focusedcolor><texturenofocus colordiffuse="FF1E293B">white.png</texturenofocus><texturefocus colordiffuse="FF10B981">white.png</texturefocus></control>
            <control type="button" id="902"><width>270</width><height>54</height><label>Debrid Cloud (Authorize)</label><font>font13</font><align>center</align><textcolor>FF10B981</textcolor><focusedcolor>FF080C14</focusedcolor><texturenofocus colordiffuse="FF1E293B">white.png</texturenofocus><texturefocus colordiffuse="FF10B981">white.png</texturefocus></control>
            <control type="button" id="906"><width>240</width><height>54</height><label>Quality: All</label><font>font13</font><align>center</align><textcolor>FFFBBF24</textcolor><focusedcolor>FF080C14</focusedcolor><texturenofocus colordiffuse="FF1E293B">white.png</texturenofocus><texturefocus colordiffuse="FF10B981">white.png</texturefocus></control>
            <control type="button" id="909"><width>130</width><height>54</height><label>Exit</label><font>font13</font><align>center</align><textcolor>FFFCA5A5</textcolor><focusedcolor>FFFFFFFF</focusedcolor><texturenofocus colordiffuse="FF7F1D1D">white.png</texturenofocus><texturefocus colordiffuse="FFEF4444">white.png</texturefocus></control>
        </control>
        <control type="label" id="102"><left>1710</left><top>26</top><width>170</width><height>38</height><align>right</align><font>font12</font><textcolor>FF94A3B8</textcolor><label>v2.7.0</label></control>

        <control type="image"><left>50</left><top>115</top><width>250</width><height>375</height><aspectratio>scale</aspectratio><fadetime>200</fadetime><texture>$INFO[Container.ListItem.Art(poster)]</texture></control>
        <control type="label"><left>340</left><top>125</top><width>1520</width><height>60</height><font>font14</font><textcolor>FFFFFFFF</textcolor><label>[B]$INFO[Container.ListItem.Label][/B]</label></control>
        <control type="label"><left>340</left><top>195</top><width>900</width><height>40</height><font>font13</font><textcolor>FF10B981</textcolor><label>[B]$INFO[Container.ListItem.Property(subtitle)][/B]</label></control>
        <control type="textbox"><left>340</left><top>245</top><width>1500</width><height>235</height><font>font13</font><textcolor>FFCBD5E1</textcolor><label>$INFO[Container.ListItem.Plot]</label></control>

        <control type="grouplist" id="8000">
            <left>30</left><top>520</top><width>1860</width><height>560</height>
            <orientation>vertical</orientation>
            <itemgap>15</itemgap>
            <scrolltime>250</scrolltime>
            <onup>9000</onup>

            <control type="group">
                <width>1860</width><height>460</height>
                <control type="label" id="103"><left>10</left><top>0</top><width>1200</width><height>40</height><font>font14</font><textcolor>FF10B981</textcolor><label>[B]TRENDING NOW[/B]</label></control>
                <control type="panel" id="5001">
                    <left>0</left><top>45</top><width>1860</width><height>410</height><orientation>horizontal</orientation><onup>9000</onup><ondown>5002</ondown>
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
            </control>

            <control type="group">
                <width>1860</width><height>460</height>
                <control type="label" id="104"><left>10</left><top>0</top><width>1200</width><height>40</height><font>font14</font><textcolor>FF10B981</textcolor><label>[B]POPULAR MOVIES[/B]</label></control>
                <control type="panel" id="5002">
                    <left>0</left><top>45</top><width>1860</width><height>410</height><orientation>horizontal</orientation><onup>5001</onup><ondown>5003</ondown>
                    <itemlayout width="255" height="400">
                        <control type="image"><left>10</left><top>10</top><width>235</width><height>350</height><aspectratio>scale</aspectratio><texture>$INFO[ListItem.Icon]</texture></control>
                        <control type="label"><left>10</left><top>365</top><width>235</width><height>30</height><font>font12</font><align>center</align><textcolor>FFE2E8F0</textcolor><label>$INFO[ListItem.Label]</label></control>
                    </itemlayout>
                    <focusedlayout width="255" height="400">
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
PM_CLIENT_ID = "888228107"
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
    raw_key = f"tmdb_v270_{endpoint}_{json.dumps(extra_params or dict())}"
    cache_key = hashlib.md5(raw_key.encode()).hexdigest()
    cached = get_cache(cache_key)
    if cached is not None:
        return cached

    params = {'api_key': tmdb_key, 'language': 'en-US'}
    if extra_params:
        params.update(extra_params)

    try:
        url = "https://" + "api." + "themoviedb.org/3/" + endpoint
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
        qr_img_url = "https://" + "api." + "qrserver.com" + urllib.parse.quote(qr_target_url)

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
        self.loaded = False
        self.row1_mode = 'catalog'
        self.quality_mode = ADDON.getSetting('quality_filter') or 'All (4K / 1080p / 720p)'

    def onInit(self):
        xbmc.executebuiltin('Dialog.Close(busydialog)')
        xbmc.executebuiltin('Dialog.Close(busydialognocancel)')
        self.update_quality_button()
        if not self.loaded:
            self.loaded = True
            self.load_default_rows()

    def update_quality_button(self):
        short_label = self.quality_mode.split(' ')[0]
        self.getControl(906).setLabel(f"Quality: {short_label}")

    def onAction(self, action):
        if action.getId() in (10, 13, 92, 110, 122) or action.getButtonCode() in (27, 61467, 61448):
            self.close()

    def populate_row(self, panel_id, label_id, endpoint, title, extra_params=None):
        if panel_id == 5001:
            self.row1_mode = 'catalog'
        self.getControl(label_id).setLabel(f"[B]{title}[/B]")
        items = fetch_tmdb(endpoint, extra_params)
        panel = self.getControl(panel_id)
        panel.reset()
        list_items = list()
        for item in items:
            m_title = item.get('title') or item.get('name') or 'Unknown'
            year = (item.get('release_date') or item.get('first_air_date') or '')[:4]
            rating = str(round(float(item.get('vote_average', 0)), 1))
            plot = item.get('overview') or 'No overview available.'
            p_path = item.get('poster_path')
            b_path = item.get('backdrop_path')
            poster = ("https://" + "image." + "tmdb.org/t/p/w342" + p_path) if p_path else ''
            fanart = ("https://" + "image." + "tmdb.org/t/p/w1280" + b_path) if b_path else ''

            li = xbmcgui.ListItem(label=m_title)
            li.setArt({'poster': poster, 'thumb': poster, 'icon': poster, 'fanart': fanart})
            li.setProperty('subtitle', f"TMDb {rating}   |   {year}")
            li.setProperty('tmdb_id', str(item.get('id', '')))
            li.setInfo('video', {'title': m_title, 'year': int(year) if year.isdigit() else 0, 'rating': float(rating), 'plot': plot})
            list_items.append(li)

        if list_items:
            panel.addItems(list_items)

    def load_default_rows(self):
        self.populate_row(5001, 103, 'trending/all/week', 'TRENDING NOW')
        self.populate_row(5002, 104, 'movie/popular', 'POPULAR MOVIES')
        self.populate_row(5003, 105, 'discover/tv', 'POPULAR ANIME & SERIES', {'with_genres': '16', 'with_original_language': 'ja', 'sort_by': 'popularity.desc'})
        self.setFocusId(5001)

    def load_authorize_cards(self):
        self.row1_mode = 'auth'
        self.getControl(103).setLabel("[B]DEBRID CLOUD & AUTHORIZE SERVICES (CLICK TO SCAN QR CODE)[/B]")
        panel = self.getControl(5001)
        panel.reset()
        services = (
            ('alldebrid', 'AllDebrid', 'alldebrid.png', 'ad_apikey', 'Scan QR Code with your phone to authorize AllDebrid instantly.'),
            ('realdebrid', 'Real-Debrid', 'realdebrid.png', 'rd_apikey', 'Scan QR Code with your phone to authorize Real-Debrid instantly.'),
            ('premiumize', 'Premiumize', 'premiumize.png', 'pm_apikey', 'Scan QR Code with your phone to authorize Premiumize.me cloud.'),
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
        self.setFocusId(5001)

    def handle_auth_click(self, srv_id, name, setting_id):
        try:
            if srv_id == 'alldebrid':
                url = "https://" + "api." + "alldebrid.com"
                res = SESSION.get(url, headers={'User-Agent': 'RyuStream/2.7.0'}, timeout=10).json()
                data = res.get('data', dict())
                pin = data.get('pin', '')
                check = data.get('check', '')
                user_url = data.get('user_url') or ("https://" + "alldebrid.com" + pin)
                base_url = data.get('base_url') or ("https://" + "alldebrid.com")
                if not pin:
                    xbmcgui.Dialog().notification('AllDebrid', 'Failed to get PIN from server', xbmcgui.NOTIFICATION_ERROR, 4000)
                    return
                qr_dlg = QRAuthDialog('Authorize AllDebrid', user_url, base_url, pin)
                qr_dlg.show()
                for _ in range(60):
                    if qr_dlg.cancelled:
                        break
                    xbmc.sleep(2000)
                    chk_url = "https://" + "api." + f"alldebrid.com{check}&pin={pin}"
                    chk = SESSION.get(chk_url, headers={'User-Agent': 'RyuStream/2.7.0'}, timeout=8).json()
                    if chk.get('data', dict()).get('activated'):
                        ADDON.setSetting('ad_apikey', chk.get('data', dict()).get('apikey', ''))
                        qr_dlg.close()
                        xbmcgui.Dialog().notification('AllDebrid', 'Connected via QR Code!', xbmcgui.NOTIFICATION_INFO, 4000)
                        self.load_authorize_cards()
                        return
                qr_dlg.close()

            elif srv_id == 'realdebrid':
                url = "https://" + "api." + f"real-debrid.com{RD_CLIENT_ID}&new_credentials=yes"
                res = SESSION.get(url, timeout=10).json()
                dev_code = res.get('device_code', '')
                user_code = res.get('user_code', '')
                ver_url = res.get('verification_url') or ("https://" + "real-debrid.com")
                direct_url = res.get('direct_verification_url') or ver_url
                if not dev_code:
                    return
                qr_dlg = QRAuthDialog('Authorize Real-Debrid', direct_url, ver_url, user_code)
                qr_dlg.show()
                for _ in range(60):
                    if qr_dlg.cancelled:
                        break
                    xbmc.sleep(2500)
                    cred_url = "https://" + "api." + f"real-debrid.com{RD_CLIENT_ID}&code={dev_code}"
                    cred_res = SESSION.get(cred_url, timeout=8)
                    if cred_res.status_code == 200:
                        creds = cred_res.json()
                        tok_url = "https://" + "api." + "real-debrid.com"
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

            elif srv_id == 'premiumize':
                url = "https://" + "www." + "premiumize.me/token"
                res = SESSION.post(url, data={'client_id': PM_CLIENT_ID, 'response_type': 'device_code'}, timeout=10).json()
                dev_code = res.get('device_code', '')
                user_code = res.get('user_code', '')
                ver_url = res.get('verification_uri') or ("https://" + "www.premiumize.me/device")
                if not dev_code:
                    return
                qr_dlg = QRAuthDialog('Authorize Premiumize', f"{ver_url}?user_code={user_code}", ver_url, user_code)
                qr_dlg.show()
                for _ in range(60):
                    if qr_dlg.cancelled:
                        break
                    xbmc.sleep(2500)
                    tok_res = SESSION.post(url, data={'client_id': PM_CLIENT_ID, 'code': dev_code, 'grant_type': 'device_code'}, timeout=8).json()
                    if tok_res.get('access_token'):
                        ADDON.setSetting('pm_apikey', tok_res['access_token'])
                        qr_dlg.close()
                        xbmcgui.Dialog().notification('Premiumize', 'Connected via QR Code!', xbmcgui.NOTIFICATION_INFO, 4000)
                        self.load_authorize_cards()
                        return
                qr_dlg.close()

            elif srv_id == 'trakt':
                url = "https://" + "api." + "trakt.tv/oauth/device/code"
                res = SESSION.post(url, json={'client_id': TRAKT_CLIENT_ID}, timeout=10).json()
                dev_code = res.get('device_code', '')
                user_code = res.get('user_code', '')
                ver_url = res.get('verification_url') or ("https://" + "trakt.tv/activate")
                if not dev_code:
                    return
                qr_dlg = QRAuthDialog('Authorize Trakt.tv', f"{ver_url}?code={user_code}", ver_url, user_code)
                qr_dlg.show()
                for _ in range(60):
                    if qr_dlg.cancelled:
                        break
                    xbmc.sleep(3000)
                    tok_url = "https://" + "api." + "trakt.tv/oauth/device/token"
                    tok_res = SESSION.post(tok_url, json={'code': dev_code, 'client_id': TRAKT_CLIENT_ID}, timeout=8)
                    if tok_res.status_code == 200:
                        ADDON.setSetting('trakt_token', tok_res.json().get('access_token', ''))
                        qr_dlg.close()
                        xbmcgui.Dialog().notification('Trakt.tv', 'Connected via QR Code!', xbmcgui.NOTIFICATION_INFO, 4000)
                        self.load_authorize_cards()
                        return
                qr_dlg.close()

            elif srv_id == 'simkl':
                url = "https://" + "api." + f"simkl.com{SIMKL_CLIENT_ID}"
                res = SESSION.get(url, timeout=10).json()
                user_code = res.get('user_code', '')
                ver_url = res.get('verification_url') or ("https://" + "simkl.com")
                if not user_code:
                    return
                qr_dlg = QRAuthDialog('Authorize Simkl', f"{ver_url}/{user_code}", ver_url, user_code)
                qr_dlg.show()
                for _ in range(60):
                    if qr_dlg.cancelled:
                        break
                    xbmc.sleep(3000)
                    chk_url = "https://" + "api." + f"simkl.com{user_code}?client_id={SIMKL_CLIENT_ID}"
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

    def select_quality_filter(self):
        options = (
            'All (4K / 1080p / 720p)',
            '1080p & 720p Only (No 4K - Low RAM TV)',
            '1080p Full HD Only',
            '4K UHD / HDR Only',
            '720p HD Only (Fastest)'
        )
        idx = xbmcgui.Dialog().select('Select Preferred Video Quality', list(options))
        if idx >= 0:
            self.quality_mode = options[idx]
            ADDON.setSetting('quality_filter', self.quality_mode)
            self.update_quality_button()
            xbmcgui.Dialog().notification('Quality Filter', self.quality_mode, xbmcgui.NOTIFICATION_INFO, 3000)

    def onClick(self, controlId):
        if controlId == 909:
            self.close()
        elif controlId == 906:
            self.select_quality_filter()
        elif controlId == 901:
            kb = xbmc.Keyboard('', 'Search Movies, TV Shows & Anime')
            kb.doModal()
            if kb.isConfirmed() and kb.getText().strip():
                q = kb.getText().strip()
                self.populate_row(5001, 103, 'search/multi', f'SEARCH RESULTS: {q.upper()}', {'query': q})
                self.setFocusId(5001)
        elif controlId == 904:
            cats = ('Reset Home (3 Rows)', 'Anime (Popular Japanese)', 'Anime Movies', 'Top Rated Movies', 'Popular TV Shows')
            idx = xbmcgui.Dialog().select('Select Catalog', list(cats))
            if idx == 0:
                self.load_default_rows()
            elif idx == 1:
                self.populate_row(5001, 103, 'discover/tv', 'POPULAR ANIME', {'with_genres': '16', 'with_original_language': 'ja', 'sort_by': 'popularity.desc'})
                self.setFocusId(5001)
            elif idx == 2:
                self.populate_row(5001, 103, 'discover/movie', 'ANIME MOVIES', {'with_genres': '16', 'with_original_language': 'ja', 'sort_by': 'popularity.desc'})
                self.setFocusId(5001)
            elif idx == 3:
                self.populate_row(5001, 103, 'movie/top_rated', 'TOP RATED MOVIES')
                self.setFocusId(5001)
            elif idx == 4:
                self.populate_row(5001, 103, 'tv/popular', 'POPULAR TV SHOWS')
                self.setFocusId(5001)
        elif controlId == 902:
            self.load_authorize_cards()
        elif controlId in (5001, 5002, 5003):
            li = self.getControl(controlId).getSelectedItem()
            if not li:
                return
            if controlId == 5001 and self.row1_mode == 'auth':
                self.handle_auth_click(li.getProperty('srv_id'), li.getLabel(), li.getProperty('setting_id'))
            else:
                xbmcgui.Dialog().ok(li.getLabel(), f"TMDb ID: {li.getProperty('tmdb_id')} | Filter: {self.quality_mode}")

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
    c = re.sub(r'2\.\d+\.\d+', '2.7.0', c)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("SUCCESS: Upgraded to v2.7.0 (Brand Logos, Premiumize QR, AllDebrid Fixed, On-Screen Quality Filter)!")
                  <control type="image"><left>3</left><top>3</top><width>249</width><height>364</height><texture colordiffuse="FF10B981">white.png</texture></control>
                        <control type="image"><left>10</left><top>10</top><width>235</width><height>350</height><aspectratio>scale</aspectratio><texture>$INFO[ListItem.Icon]</texture></control>
                        <control type="label"><left>10</left><top>365</top><width>235</width><height>30</height><font>font12</font><align>center</align><textcolor>FF10B981</textcolor><label>[B]$INFO[ListItem.Label][/B]</label></control>
                    </focusedlayout>
                </control>
            </control>

            <control type="group">
                <width>1860</width><height>460</height>
                <control type="label" id="105"><left>10</left><top>0</top><width>1200</width><height>40</height><font>font14</font><textcolor>FF10B981</textcolor><label>[B]POPULAR ANIME &amp; SERIES[/B]</label></control>
                <control type="panel" id="5003">
                    <left>0</left><top>45</top><width>1860</width><height>410</height><orientation>horizontal</orientation><onup>5002</onup>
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
            </control>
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
PM_CLIENT_ID = "888228107"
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
    raw_key = f"tmdb_v270_{endpoint}_{json.dumps(extra_params or dict())}"
    cache_key = hashlib.md5(raw_key.encode()).hexdigest()
    cached = get_cache(cache_key)
    if cached is not None:
        return cached

    params = {'api_key': tmdb_key, 'language': 'en-US'}
    if extra_params:
        params.update(extra_params)

    try:
        url = "https://" + "api." + "themoviedb.org/3/" + endpoint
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
        qr_img_url = "https://" + "api." + "qrserver.com" + urllib.parse.quote(qr_target_url)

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
        self.loaded = False
        self.row1_mode = 'catalog'
        self.quality_mode = ADDON.getSetting('quality_filter') or 'All (4K / 1080p / 720p)'

    def onInit(self):
        xbmc.executebuiltin('Dialog.Close(busydialog)')
        xbmc.executebuiltin('Dialog.Close(busydialognocancel)')
        self.update_quality_button()
        if not self.loaded:
            self.loaded = True
            self.load_default_rows()

    def update_quality_button(self):
        short_label = self.quality_mode.split(' ')[0]
        self.getControl(906).setLabel(f"Quality: {short_label}")

    def onAction(self, action):
        if action.getId() in (10, 13, 92, 110, 122) or action.getButtonCode() in (27, 61467, 61448):
            self.close()

    def populate_row(self, panel_id, label_id, endpoint, title, extra_params=None):
        if panel_id == 5001:
            self.row1_mode = 'catalog'
        self.getControl(label_id).setLabel(f"[B]{title}[/B]")
        items = fetch_tmdb(endpoint, extra_params)
        panel = self.getControl(panel_id)
        panel.reset()
        list_items = list()
        for item in items:
            m_title = item.get('title') or item.get('name') or 'Unknown'
            year = (item.get('release_date') or item.get('first_air_date') or '')[:4]
            rating = str(round(float(item.get('vote_average', 0)), 1))
            plot = item.get('overview') or 'No overview available.'
            p_path = item.get('poster_path')
            b_path = item.get('backdrop_path')
            poster = ("https://" + "image." + "tmdb.org/t/p/w342" + p_path) if p_path else ''
            fanart = ("https://" + "image." + "tmdb.org/t/p/w1280" + b_path) if b_path else ''

            li = xbmcgui.ListItem(label=m_title)
            li.setArt({'poster': poster, 'thumb': poster, 'icon': poster, 'fanart': fanart})
            li.setProperty('subtitle', f"TMDb {rating}   |   {year}")
            li.setProperty('tmdb_id', str(item.get('id', '')))
            li.setInfo('video', {'title': m_title, 'year': int(year) if year.isdigit() else 0, 'rating': float(rating), 'plot': plot})
            list_items.append(li)

        if list_items:
            panel.addItems(list_items)

    def load_default_rows(self):
        self.populate_row(5001, 103, 'trending/all/week', 'TRENDING NOW')
        self.populate_row(5002, 104, 'movie/popular', 'POPULAR MOVIES')
        self.populate_row(5003, 105, 'discover/tv', 'POPULAR ANIME & SERIES', {'with_genres': '16', 'with_original_language': 'ja', 'sort_by': 'popularity.desc'})
        self.setFocusId(5001)

    def load_authorize_cards(self):
        self.row1_mode = 'auth'
        self.getControl(103).setLabel("[B]DEBRID CLOUD & AUTHORIZE SERVICES (CLICK TO SCAN QR CODE)[/B]")
        panel = self.getControl(5001)
        panel.reset()
        services = (
            ('alldebrid', 'AllDebrid', 'alldebrid.png', 'ad_apikey', 'Scan QR Code with your phone to authorize AllDebrid instantly.'),
            ('realdebrid', 'Real-Debrid', 'realdebrid.png', 'rd_apikey', 'Scan QR Code with your phone to authorize Real-Debrid instantly.'),
            ('premiumize', 'Premiumize', 'premiumize.png', 'pm_apikey', 'Scan QR Code with your phone to authorize Premiumize.me cloud.'),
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
        self.setFocusId(5001)

    def handle_auth_click(self, srv_id, name, setting_id):
        try:
            if srv_id == 'alldebrid':
                url = "https://" + "api." + "alldebrid.com"
                res = SESSION.get(url, headers={'User-Agent': 'RyuStream/2.7.0'}, timeout=10).json()
                data = res.get('data', dict())
                pin = data.get('pin', '')
                check = data.get('check', '')
                user_url = data.get('user_url') or ("https://" + "alldebrid.com" + pin)
                base_url = data.get('base_url') or ("https://" + "alldebrid.com")
                if not pin:
                    xbmcgui.Dialog().notification('AllDebrid', 'Failed to get PIN from server', xbmcgui.NOTIFICATION_ERROR, 4000)
                    return
                qr_dlg = QRAuthDialog('Authorize AllDebrid', user_url, base_url, pin)
                qr_dlg.show()
                for _ in range(60):
                    if qr_dlg.cancelled:
                        break
                    xbmc.sleep(2000)
                    chk_url = "https://" + "api." + f"alldebrid.com{check}&pin={pin}"
                    chk = SESSION.get(chk_url, headers={'User-Agent': 'RyuStream/2.7.0'}, timeout=8).json()
                    if chk.get('data', dict()).get('activated'):
                        ADDON.setSetting('ad_apikey', chk.get('data', dict()).get('apikey', ''))
                        qr_dlg.close()
                        xbmcgui.Dialog().notification('AllDebrid', 'Connected via QR Code!', xbmcgui.NOTIFICATION_INFO, 4000)
                        self.load_authorize_cards()
                        return
                qr_dlg.close()

            elif srv_id == 'realdebrid':
                url = "https://" + "api." + f"real-debrid.com{RD_CLIENT_ID}&new_credentials=yes"
                res = SESSION.get(url, timeout=10).json()
                dev_code = res.get('device_code', '')
                user_code = res.get('user_code', '')
                ver_url = res.get('verification_url') or ("https://" + "real-debrid.com")
                direct_url = res.get('direct_verification_url') or ver_url
                if not dev_code:
                    return
                qr_dlg = QRAuthDialog('Authorize Real-Debrid', direct_url, ver_url, user_code)
                qr_dlg.show()
                for _ in range(60):
                    if qr_dlg.cancelled:
                        break
                    xbmc.sleep(2500)
                    cred_url = "https://" + "api." + f"real-debrid.com{RD_CLIENT_ID}&code={dev_code}"
                    cred_res = SESSION.get(cred_url, timeout=8)
                    if cred_res.status_code == 200:
                        creds = cred_res.json()
                        tok_url = "https://" + "api." + "real-debrid.com"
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

            elif srv_id == 'premiumize':
                url = "https://" + "www." + "premiumize.me/token"
                res = SESSION.post(url, data={'client_id': PM_CLIENT_ID, 'response_type': 'device_code'}, timeout=10).json()
                dev_code = res.get('device_code', '')
                user_code = res.get('user_code', '')
                ver_url = res.get('verification_uri') or ("https://" + "www.premiumize.me/device")
                if not dev_code:
                    return
                qr_dlg = QRAuthDialog('Authorize Premiumize', f"{ver_url}?user_code={user_code}", ver_url, user_code)
                qr_dlg.show()
                for _ in range(60):
                    if qr_dlg.cancelled:
                        break
                    xbmc.sleep(2500)
                    tok_res = SESSION.post(url, data={'client_id': PM_CLIENT_ID, 'code': dev_code, 'grant_type': 'device_code'}, timeout=8).json()
                    if tok_res.get('access_token'):
                        ADDON.setSetting('pm_apikey', tok_res['access_token'])
                        qr_dlg.close()
                        xbmcgui.Dialog().notification('Premiumize', 'Connected via QR Code!', xbmcgui.NOTIFICATION_INFO, 4000)
                        self.load_authorize_cards()
                        return
                qr_dlg.close()

            elif srv_id == 'trakt':
                url = "https://" + "api." + "trakt.tv/oauth/device/code"
                res = SESSION.post(url, json={'client_id': TRAKT_CLIENT_ID}, timeout=10).json()
                dev_code = res.get('device_code', '')
                user_code = res.get('user_code', '')
                ver_url = res.get('verification_url') or ("https://" + "trakt.tv/activate")
                if not dev_code:
                    return
                qr_dlg = QRAuthDialog('Authorize Trakt.tv', f"{ver_url}?code={user_code}", ver_url, user_code)
                qr_dlg.show()
                for _ in range(60):
                    if qr_dlg.cancelled:
                        break
                    xbmc.sleep(3000)
                    tok_url = "https://" + "api." + "trakt.tv/oauth/device/token"
                    tok_res = SESSION.post(tok_url, json={'code': dev_code, 'client_id': TRAKT_CLIENT_ID}, timeout=8)
                    if tok_res.status_code == 200:
                        ADDON.setSetting('trakt_token', tok_res.json().get('access_token', ''))
                        qr_dlg.close()
                        xbmcgui.Dialog().notification('Trakt.tv', 'Connected via QR Code!', xbmcgui.NOTIFICATION_INFO, 4000)
                        self.load_authorize_cards()
                        return
                qr_dlg.close()

            elif srv_id == 'simkl':
                url = "https://" + "api." + f"simkl.com{SIMKL_CLIENT_ID}"
                res = SESSION.get(url, timeout=10).json()
                user_code = res.get('user_code', '')
                ver_url = res.get('verification_url') or ("https://" + "simkl.com")
                if not user_code:
                    return
                qr_dlg = QRAuthDialog('Authorize Simkl', f"{ver_url}/{user_code}", ver_url, user_code)
                qr_dlg.show()
                for _ in range(60):
                    if qr_dlg.cancelled:
                        break
                    xbmc.sleep(3000)
                    chk_url = "https://" + "api." + f"simkl.com{user_code}?client_id={SIMKL_CLIENT_ID}"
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

    def select_quality_filter(self):
        options = (
            'All (4K / 1080p / 720p)',
            '1080p & 720p Only (No 4K - Low RAM TV)',
            '1080p Full HD Only',
            '4K UHD / HDR Only',
            '720p HD Only (Fastest)'
        )
        idx = xbmcgui.Dialog().select('Select Preferred Video Quality', list(options))
        if idx >= 0:
            self.quality_mode = options[idx]
            ADDON.setSetting('quality_filter', self.quality_mode)
            self.update_quality_button()
            xbmcgui.Dialog().notification('Quality Filter', self.quality_mode, xbmcgui.NOTIFICATION_INFO, 3000)

    def onClick(self, controlId):
        if controlId == 909:
            self.close()
        elif controlId == 906:
            self.select_quality_filter()
        elif controlId == 901:
            kb = xbmc.Keyboard('', 'Search Movies, TV Shows & Anime')
            kb.doModal()
            if kb.isConfirmed() and kb.getText().strip():
                q = kb.getText().strip()
                self.populate_row(5001, 103, 'search/multi', f'SEARCH RESULTS: {q.upper()}', {'query': q})
                self.setFocusId(5001)
        elif controlId == 904:
            cats = ('Reset Home (3 Rows)', 'Anime (Popular Japanese)', 'Anime Movies', 'Top Rated Movies', 'Popular TV Shows')
            idx = xbmcgui.Dialog().select('Select Catalog', list(cats))
            if idx == 0:
                self.load_default_rows()
            elif idx == 1:
                self.populate_row(5001, 103, 'discover/tv', 'POPULAR ANIME', {'with_genres': '16', 'with_original_language': 'ja', 'sort_by': 'popularity.desc'})
                self.setFocusId(5001)
            elif idx == 2:
                self.populate_row(5001, 103, 'discover/movie', 'ANIME MOVIES', {'with_genres': '16', 'with_original_language': 'ja', 'sort_by': 'popularity.desc'})
                self.setFocusId(5001)
            elif idx == 3:
                self.populate_row(5001, 103, 'movie/top_rated', 'TOP RATED MOVIES')
                self.setFocusId(5001)
            elif idx == 4:
                self.populate_row(5001, 103, 'tv/popular', 'POPULAR TV SHOWS')
                self.setFocusId(5001)
        elif controlId == 902:
            self.load_authorize_cards()
        elif controlId in (5001, 5002, 5003):
            li = self.getControl(controlId).getSelectedItem()
            if not li:
                return
            if controlId == 5001 and self.row1_mode == 'auth':
                self.handle_auth_click(li.getProperty('srv_id'), li.getLabel(), li.getProperty('setting_id'))
            else:
                xbmcgui.Dialog().ok(li.getLabel(), f"TMDb ID: {li.getProperty('tmdb_id')} | Filter: {self.quality_mode}")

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
    c = re.sub(r'2\.\d+\.\d+', '2.7.0', c)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("SUCCESS: Upgraded to v2.7.0 (Brand Logos, Premiumize QR, AllDebrid Fixed, On-Screen Quality Filter)!")
