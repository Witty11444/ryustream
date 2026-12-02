import os
import re
import hashlib
import zipfile

py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

# 1. กวาดล้าง def onClick, def open_more_menu, และ def handle_more_tile เดิมออกให้หมดทุกจุดในไฟล์
py = re.sub(r'\n    def onClick\(self, controlId\):.*?(?=\n    def |\nclass |\nif __name__|\Z)', '', py, flags=re.DOTALL)
py = re.sub(r'\n    def open_more_menu\(self\):.*?(?=\n    def |\nclass |\nif __name__|\Z)', '', py, flags=re.DOTALL)
py = re.sub(r'\n    def handle_more_tile\(self, act\):.*?(?=\n    def |\nclass |\nif __name__|\Z)', '', py, flags=re.DOTALL)

# 2. เขียนชุดคำสั่ง onClick + More Tiles เพียงชุดเดียวที่ถูกต้อง 100%
master_handlers = '''
    def open_more_menu(self):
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
                xbmcgui.Dialog().notification('Anime Error', str(e)[:50], xbmcgui.NOTIFICATION_ERROR, 3000)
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
            xbmcgui.Dialog().notification('Click Error', str(e)[:60], xbmcgui.NOTIFICATION_ERROR, 4000)
'''

# แทรกเข้าไปในคลาสหลัก (ก่อน def onAction หรือก่อน if __name__)
if '    def onAction(self, action):' in py:
    py = py.replace('    def onAction(self, action):', master_handlers + '\n    def onAction(self, action):', 1)
else:
    py = py.replace("if __name__ == '__main__':", master_handlers + "\n\nif __name__ == '__main__':")

with open(py_path, 'w', encoding='utf-8', newline='\n') as f:
    f.write(py)

# 3. อัปเดตเป็น v3.2.8 ใน addon.xml, ryu_home.xml, index.html, addons.xml, md5 และแพ็ก zip
for path in ['plugin.video.ryustream/addon.xml', 'index.html', 'plugin.video.ryustream/resources/skins/Default/1080i/ryu_home.xml']:
    if os.path.exists(path):
        with open(path, 'r', encoding='utf-8') as f:
            c = f.read()
        c = re.sub(r'3\.2\.\d+', '3.2.8', c)
        c = re.sub(r'(<import\s+addon="xbmc\.python"[^>]*version=")[^"]+(")', r'\g<1>3.0.0\g<2>', c)
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(c)

for fn in os.listdir('plugin.video.ryustream'):
    if fn.endswith('.zip'):
        os.remove(os.path.join('plugin.video.ryustream', fn))

with zipfile.ZipFile('plugin.video.ryustream/plugin.video.ryustream-3.2.8.zip', 'w', zipfile.ZIP_DEFLATED) as zf:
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

print("SUCCESS: Cleaned duplicate onClick & built RyuStream v3.2.8!")
