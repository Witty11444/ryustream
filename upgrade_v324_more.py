import os
import re
import hashlib
import zipfile

# 1. ปรับแถบเมนูด้านบนใน ryu_home.xml ให้เหลือเฉพาะปุ่มหลัก + ปุ่ม More ▾ (ไม่ทับโลโก้ RYUSTREAM)
xml_path = 'plugin.video.ryustream/resources/skins/Default/1080i/ryu_home.xml'
with open(xml_path, 'r', encoding='utf-8') as f:
    ui = f.read()

clean_top_bar = '''<control type="grouplist" id="9000">
            <left>350</left><top>18</top><width>1380</width><height>54</height>
            <orientation>horizontal</orientation><itemgap>24</itemgap><align>left</align>
            <control type="button" id="901"><width>140</width><height>54</height><label>Home</label><font>font13</font><align>center</align><textcolor>FFFFFFFF</textcolor><focusedcolor>FF10B981</focusedcolor><texturenofocus></texturenofocus><texturefocus></texturefocus><animation effect="zoom" start="100" end="110" time="120" center="auto">Focus</animation></control>
            <control type="button" id="904"><width>170</width><height>54</height><label>Search</label><font>font13</font><align>center</align><textcolor>FFFFFFFF</textcolor><focusedcolor>FF10B981</focusedcolor><texturenofocus></texturenofocus><texturefocus></texturefocus><animation effect="zoom" start="100" end="110" time="120" center="auto">Focus</animation></control>
            <control type="button" id="902"><width>260</width><height>54</height><label>Debrid Cloud</label><font>font13</font><align>center</align><textcolor>FFFFFFFF</textcolor><focusedcolor>FF10B981</focusedcolor><texturenofocus></texturenofocus><texturefocus></texturefocus><animation effect="zoom" start="100" end="110" time="120" center="auto">Focus</animation></control>
            <control type="button" id="910"><width>180</width><height>54</height><label>More v</label><font>font13</font><align>center</align><textcolor>FF10B981</textcolor><focusedcolor>FF34D399</focusedcolor><texturenofocus></texturenofocus><texturefocus></texturefocus><animation effect="zoom" start="100" end="110" time="120" center="auto">Focus</animation></control>
            <control type="button" id="909"><width>120</width><height>54</height><label>Exit</label><font>font13</font><align>center</align><textcolor>FFF87171</textcolor><focusedcolor>FFEF4444</focusedcolor><texturenofocus></texturenofocus><texturefocus></texturefocus><animation effect="zoom" start="100" end="110" time="120" center="auto">Focus</animation></control>
        </control>'''

ui = re.sub(r'<control type="grouplist" id="9000">.*?</control>\s*</control>', clean_top_bar, ui, flags=re.DOTALL)
ui = re.sub(r'3\.\d+\.\d+', '3.2.4', ui)

with open(xml_path, 'w', encoding='utf-8', newline='\n') as f:
    f.write(ui)

# 2. แก้บั๊กปุ่ม Home / Search / Discover / My Lists และเพิ่มเมนู More v ใน default.py
py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

# ป้องกัน Error หากเรียก update_quality_button / update_scraper_button ที่ไม่มีปุ่มบนบาร์แล้ว
py = re.sub(r'def update_quality_button\(self\):.*?(?=\n    def )', 'def update_quality_button(self):\n        pass\n', py, flags=re.DOTALL)
py = re.sub(r'def update_scraper_button\(self\):.*?(?=\n    def )', 'def update_scraper_button(self):\n        pass\n', py, flags=re.DOTALL)

# เพิ่มฟังก์ชัน open_more_menu แบบ BetterPOV และแก้ onClick ให้ตรงปุ่ม 100%
more_menu_fn = '''    def open_more_menu(self):
        q_short = self.quality_mode.split(' ')[0]
        s_short = self.scraper_mode.split(' ')[0]
        options = [
            "Discover  (Movies / TV Series / Anime)",
            "My Lists  (Trakt • Simkl • MDBList Watchlist)",
            f"Scraper Engine  [Current: {s_short}]",
            f"Quality Filter  [Current: {q_short}]"
        ]
        idx = xbmcgui.Dialog().select('RyuStream • More Options', options)
        if idx == 0:
            self.open_discover_menu()
        elif idx == 1:
            self.open_mdblist_watchlists()
        elif idx == 2:
            self.select_scraper_mode()
        elif idx == 3:
            self.select_quality_filter()
'''

if 'def open_more_menu' not in py:
    py = py.replace('    def open_discover_menu(self):', more_menu_fn + '\n    def open_discover_menu(self):')

# เขียนบล็อก onClick ใหม่ให้ชัดเจน ป้องกันปุ่ม Home (901) ไปซ้อนกับ Search (904)
new_onclick = '''    def onClick(self, controlId):
        if controlId == 901:
            self.load_home_catalogs()
        elif controlId == 904:
            self.open_search_dialog()
        elif controlId == 902:
            self.open_debrid_menu()
        elif controlId == 910:
            self.open_more_menu()
        elif controlId == 908:
            self.open_discover_menu()
        elif controlId == 905:
            self.open_mdblist_watchlists()
        elif controlId == 906:
            self.select_quality_filter()
        elif controlId == 907:
            self.select_scraper_mode()
        elif controlId == 909:
            self.close()'''

py = re.sub(r'    def onClick\(self, controlId\):.*?(?=\n    def )', new_onclick + '\n', py, flags=re.DOTALL)

with open(py_path, 'w', encoding='utf-8', newline='\n') as f:
    f.write(py)

# 3. อัปเดตเป็น v3.2.4 ใน addon.xml, index.html, addons.xml, md5 และแพ็ก zip
for path in ['plugin.video.ryustream/addon.xml', 'index.html']:
    if os.path.exists(path):
        with open(path, 'r', encoding='utf-8') as f:
            c = f.read()
        c = re.sub(r'3\.\d+\.\d+', '3.2.4', c)
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(c)

for fn in os.listdir('plugin.video.ryustream'):
    if fn.endswith('.zip'):
        os.remove(os.path.join('plugin.video.ryustream', fn))

with zipfile.ZipFile('plugin.video.ryustream/plugin.video.ryustream-3.2.4.zip', 'w', zipfile.ZIP_DEFLATED) as zf:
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

print("SUCCESS: Built RyuStream v3.2.4 with BetterPOV 'More v' menu & fixed button bindings!")
