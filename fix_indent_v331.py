import os
import re
import ast
import hashlib
import zipfile

py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

# หาชื่อคลาสหลักที่สืบทอดมาจาก WindowXML
m_cls = re.search(r'class\s+(\w+)\s*\(\s*xbmcgui\.WindowXML', py)
main_win_cls = m_cls.group(1) if m_cls else 'RyuStreamWindow'

# ลบ onClick, open_more_menu, handle_more_tile, onAction, router และ __main__ เดิมออกทั้งหมดก่อน
for fn_name in ('onClick', 'open_more_menu', 'handle_more_tile', 'onAction'):
    py = re.sub(rf'\n\s*def\s+{fn_name}\s*\([^)]*\):.*?(?=\n\s*def\s+|\nclass\s+|\nif\s+__name__|\Z)', '', py, flags=re.DOTALL)

py = re.sub(r'\ndef\s+router\s*\([^)]*\):.*', '', py, flags=re.DOTALL)
py = re.sub(r'\nif\s+__name__\s*==.*', '', py, flags=re.DOTALL)

# ใส่เมธอดทั้งหมดเข้าไป "ข้างในคลาสหลัก" (ย่อหน้า 4 ช่อง) และวาง router() ไว้ "นอกคลาส" ด้านล่างสุด
clean_tail = f'''

    def open_more_menu(self):
        try:
            q_mode = getattr(self, 'quality_mode', 'All (4K / 1080p / 720p)').split(' ')[0]
            s_mode = getattr(self, 'scraper_mode', 'Internal (8 POV-Style Scrapers)').split(' ')[0]
            tiles = [
                ('Discover', 'Movies • Series • Anime', 'tile_discover.png', 'discover'),
                ('My Lists', 'Trakt • Simkl • MDBList', 'tile_lists.png', 'lists'),
                ('Anime Hub', 'Trending Japanese Anime', 'tile_anime.png', 'anime'),
                (f'Scraper: {{s_mode}}', 'Switch Internal / External', 'tile_scraper.png', 'scraper'),
                (f'Quality: {{q_mode}}', 'Filter 4K / 1080p / 720p', 'tile_quality.png', 'quality'),
                ('Debrid & Accounts', 'QR Code Auth & Cloud', 'tile_cloud.png', 'debrid')
            ]
            built = list()
            for title, sub, icon_fn, act in tiles:
                icon_path = os.path.join(ADDON_PATH, 'resources', 'skins', 'Default', 'media', icon_fn)
                li = xbmcgui.ListItem(label=title, label2=sub)
                li.setProperty('more_action', act)
                li.setArt({{'poster': icon_path, 'thumb': icon_path, 'icon': icon_path}})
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
                res = SESSION.get(t_url, params={{'api_key': TMDB_KEY, 'with_genres': '16', 'with_original_language': 'ja', 'sort_by': 'popularity.desc'}}, timeout=8).json()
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

    def onAction(self, action):
        if action.getId() in (10, 13, 92, 110, 122) or action.getButtonCode() in (27, 61467, 61448):
            self.close()


def router():
    try:
        handle = int(sys.argv[1])
        xbmcplugin.endOfDirectory(handle, succeeded=True, cacheToDisc=False)
    except Exception:
        pass
    win = {main_win_cls}('ryu_home.xml', ADDON_PATH, 'Default', '1080i')
    win.doModal()
    del win


if __name__ == '__main__':
    router()
'''

py = py.strip() + clean_tail
ast.parse(py)

with open(py_path, 'w', encoding='utf-8', newline='\n') as f:
    f.write(py.strip() + '\n')

# อัปเดตเวอร์ชันเป็น 3.3.1 ใน addon.xml, ryu_home.xml, index.html (ล็อก xbmc.python="3.0.0")
for path in ['plugin.video.ryustream/addon.xml', 'index.html', 'plugin.video.ryustream/resources/skins/Default/1080i/ryu_home.xml']:
    if os.path.exists(path):
        with open(path, 'r', encoding='utf-8') as f:
            c = f.read()
        c = re.sub(r'3\.3\.\d+', '3.3.1', c)
        c = re.sub(r'(<import\s+addon="xbmc\.python"[^>]*version=")[^"]+(")', r'\g<1>3.0.0\g<2>', c)
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(c)

# ลบ zip เก่าและแพ็ก plugin.video.ryustream-3.3.1.zip ใหม่
for fn in os.listdir('plugin.video.ryustream'):
    if fn.endswith('.zip'):
        os.remove(os.path.join('plugin.video.ryustream', fn))

with zipfile.ZipFile('plugin.video.ryustream/plugin.video.ryustream-3.3.1.zip', 'w', zipfile.ZIP_DEFLATED) as zf:
    for root, dirs, files in os.walk('plugin.video.ryustream'):
        for file in files:
            if not file.endswith('.zip'):
                rel = os.path.relpath(os.path.join(root, file), '.').replace('\\', '/')
                zf.write(os.path.join(root, file), rel)

# สร้าง addons.xml และ addons.xml.md5 ใหม่ (v3.3.1)
blocks = list()
for folder in ['repository.ryustream', 'plugin.video.ryustream']:
    with open(os.path.join(folder, 'addon.xml'), 'r', encoding='utf-8') as f:
        lines = [line for line in f.read().strip().splitlines() if not line.strip().startswith('<?xml')]
        blocks.append('\n'.join(lines))

full_addons = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<addons>\n' + '\n'.join(blocks) + '\n</addons>\n'
with open('addons.xml', 'w', encoding='utf-8', newline='\n') as f:
    f.write(full_addons)

md5_hex = hashlib.md5(full_addons.encode('utf-8')).hexdigest()
with open('addons.xml.md5', 'w', encoding='utf-8', newline='\n') as f:
    f.write(md5_hex)

print(f"SUCCESS: Placed onClick & More v cleanly inside '{main_win_cls}' & built v3.3.1!")
