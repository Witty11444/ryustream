import os
import re
import zlib
import struct
import hashlib
import zipfile

# 1. สร้างไอคอน PNG สไตล์มินิมอลสีเขียวมรกต/ทอง/ฟ้า สำหรับการ์ดในเมนู More (ไม่ต้องพึ่ง PIL)
media_dir = 'plugin.video.ryustream/resources/skins/Default/media'
os.makedirs(media_dir, exist_ok=True)

def make_tile_icon(filename, bg_rgb, fg_rgb, shape):
    w, h = 160, 160
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        for x in range(w):
            dx, dy = x - 80, y - 80
            dist = (dx*dx + dy*dy) ** 0.5
            is_fg = False
            if shape == 'compass' and (42 < dist < 52 or (abs(dx + dy) < 8 and dist < 40)):
                is_fg = True
            elif shape == 'list' and (-40 < dx < 40 and abs(dy) in (0,1,2,3,24,25,26,27)):
                is_fg = True
            elif shape == 'anime' and (dist < 46 and (dx*dx + (dy+10)*(dy+10)) > 900):
                is_fg = True
            elif shape == 'bolt' and (-18 < dx < 18 and -45 < dy < 45 and abs(dx*2 + dy) < 28):
                is_fg = True
            elif shape == '4k' and ((-45 < dx < 45 and -30 < dy < 30) and not (-35 < dx < 35 and -20 < dy < 20)):
                is_fg = True
            elif shape == 'cloud' and ((dx+15)**2 + dy**2 < 900 or (dx-18)**2 + (dy+4)**2 < 700 or (-30 < dx < 32 and 0 < dy < 28)):
                is_fg = True
            r, g, b = fg_rgb if is_fg else bg_rgb
            raw.extend([r, g, b, 255])

    def chunk(tag, data):
        return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", zlib.crc32(tag + data) & 0xffffffff)

    png = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack("!IIBBBBB", w, h, 8, 6, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(bytes(raw), 9)) + chunk(b'IEND', b'')
    with open(os.path.join(media_dir, filename), 'wb') as f:
        f.write(png)

make_tile_icon('tile_discover.png', (15, 23, 42), (16, 185, 129), 'compass')
make_tile_icon('tile_lists.png', (15, 23, 42), (56, 189, 248), 'list')
make_tile_icon('tile_anime.png', (15, 23, 42), (244, 114, 182), 'anime')
make_tile_icon('tile_scraper.png', (15, 23, 42), (251, 191, 36), 'bolt')
make_tile_icon('tile_quality.png', (15, 23, 42), (167, 139, 250), '4k')
make_tile_icon('tile_cloud.png', (15, 23, 42), (52, 211, 153), 'cloud')

# 2. อัปเดต default.py ให้ปุ่ม More v แสดงการ์ดไทล์พร้อมไอคอนบนแถวด้านล่างแบบ BetterPOV และแก้ปุ่ม Home
py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

betterpov_more_code = '''    def open_more_menu(self):
        try:
            q_mode = getattr(self, 'quality_mode', 'All (4K / 1080p / 720p)').split(' ')
            s_mode = getattr(self, 'scraper_mode', 'Internal (8 POV-Style Scrapers)').split(' ')
            tiles = [
                ('Discover', 'Movies • Series • Anime', 'tile_discover.png', 'discover'),
                ('My Lists', 'Trakt • Simkl • MDBList', 'tile_lists.png', 'lists'),
                ('Anime Hub', 'Trending Japanese Anime', 'tile_anime.png', 'anime'),
                (f'Scraper: {s_mode}', 'Switch Internal / External', 'tile_scraper.png', 'scraper'),
                (f'Quality: {q_mode}', 'Filter 4K / 1080p / 720p', 'tile_quality.png', 'quality'),
                ('Debrid & Accounts', 'QR Code Auth & Cloud', 'tile_cloud.png', 'debrid')
            ]
            built = list()
            for title, sub, icon_fn, act in tiles:
                icon_path = os.path.join(ADDON_PATH, 'resources', 'skins', 'Default', 'media', icon_fn)
                li = xbmcgui.ListItem(label=title, label2=sub)
                li.setProperty('more_action', act)
                li.setArt({'poster': icon_path, 'thumb': icon_path, 'icon': icon_path})
                built.append(li)

            self.getControl(201).setLabel("More  •  Tools, Lists & Preferences")
            ctrl = self.getControl(1001)
            ctrl.reset()
            ctrl.addItems(built)
            self.setFocusId(1001)
        except Exception as e:
            xbmcgui.Dialog().notification('More Error', str(e)[:60], xbmcgui.NOTIFICATION_ERROR, 4000)

    def handle_more_tile(self, act):
        if act == 'discover':
            self.open_discover_menu()
        elif act == 'lists':
            self.open_mdblist_watchlists()
        elif act == 'anime':
            try:
                s = chr(47)
                t_url = "https:" + s + s + "api." + "themoviedb.org" + s + "3" + s + "discover" + s + "tv"
                res = SESSION.get(t_url, params={'api_key': TMDB_KEY, 'with_genres': '16', 'with_original_language': 'ja', 'sort_by': 'popularity.desc'}, timeout=8).json()
                items = build_tmdb_items(res.get('results', list()), 'tv')
                if items:
                    self._apply_list_to_row(items, "Anime Hub • Trending Japanese Anime")
            except Exception as e:
                xbmcgui.Dialog().notification('Anime Hub Error', str(e)[:50], xbmcgui.NOTIFICATION_ERROR, 3000)
        elif act == 'scraper':
            self.select_scraper_mode()
            self.open_more_menu()
        elif act == 'quality':
            self.select_quality_filter()
            self.open_more_menu()
        elif act == 'debrid':
            self.open_debrid_menu()

    def onClick(self, controlId):
        try:
            if controlId == 901:
                # รีโหลดหน้า Home หลักกลับมาเหมือนตอนเปิดแอปครั้งแรก
                self.close()
                xbmc.executebuiltin('RunAddon(plugin.video.ryustream)')
            elif controlId == 904:
                self.open_search_dialog()
            elif controlId == 902:
                self.open_debrid_menu()
            elif controlId == 910:
                self.open_more_menu()
            elif controlId == 909:
                self.close()
            elif controlId in (1001, 1002, 1003, 1004, 1005):
                ctrl = self.getControl(controlId)
                li = ctrl.getSelectedItem()
                if li:
                    more_act = li.getProperty('more_action')
                    if more_act:
                        self.handle_more_tile(more_act)
                    elif hasattr(self, 'play_media_item'):
                        self.play_media_item(li)
        except Exception as e:
            xbmcgui.Dialog().notification('Menu Error', str(e)[:60], xbmcgui.NOTIFICATION_ERROR, 4000)
'''

py = re.sub(r'    def open_more_menu\(self\):.*?(?=\n    def onAction)', betterpov_more_code + '\n', py, flags=re.DOTALL)
with open(py_path, 'w', encoding='utf-8', newline='\n') as f:
    f.write(py)

# 3. อัปเดตเป็น v3.2.7 ใน addon.xml, ryu_home.xml, index.html, addons.xml, md5 และแพ็ก zip
for path in ['plugin.video.ryustream/addon.xml', 'index.html', 'plugin.video.ryustream/resources/skins/Default/1080i/ryu_home.xml']:
    if os.path.exists(path):
        with open(path, 'r', encoding='utf-8') as f:
            c = f.read()
        c = re.sub(r'3\.2\.\d+', '3.2.7', c)
        c = re.sub(r'(<import\s+addon="xbmc\.python"[^>]*version=")[^"]+(")', r'\g<1>3.0.0\g<2>', c)
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(c)

for fn in os.listdir('plugin.video.ryustream'):
    if fn.endswith('.zip'):
        os.remove(os.path.join('plugin.video.ryustream', fn))

with zipfile.ZipFile('plugin.video.ryustream/plugin.video.ryustream-3.2.7.zip', 'w', zipfile.ZIP_DEFLATED) as zf:
    for root, dirs, files in os.walk('plugin.video.ryustream'):
        for file in files:
            if not file.endswith('.zip'):
                rel = os.path.relpath(os.path.join(root, file), '.').replace('\\', '/')
                zf.write(os.path.join(root, file), rel)

blocks = list()
for folder in ['repository.ryustream', 'plugin.video.ryustream']:
    with open(os.path.join(folder, 'addon.xml'), 'r', encoding='utf-8') as f:
        lines = [line for line in f.read().strip().splitlines() if not line.strip().startswith('<?xml')]
        blocks.append('\n'.join(lines))

full_addons = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<addons>\n' + '\n'.join(blocks) + '\n</addons>\n'
with open('addons.xml', 'w', encoding='utf-8', newline='\n') as f:
    f.write(full_addons)
with open('addons.xml.md5', 'w', encoding='utf-8', newline='\n') as f:
    f.write(hashlib.md5(full_addons.encode('utf-8')).hexdigest())

print("SUCCESS: Built v3.2.7 with BetterPOV 'More' Icon Tiles & fixed Home reset!")
