import os
import re
import hashlib
import zipfile

xml_path = 'plugin.video.ryustream/resources/skins/Default/1080i/ryu_home.xml'
with open(xml_path, 'r', encoding='utf-8') as f:
    ui = f.read()

# แทนที่รายการปุ่มใน <control type="grouplist" id="9000"> ให้มีครบทุกปุ่มและพอดีความกว้างหน้าจอ 1920px
new_menu_buttons = '''<control type="grouplist" id="9000">
            <left>260</left><top>18</top><width>1560</width><height>54</height>
            <orientation>horizontal</orientation><itemgap>8</itemgap><align>left</align>
            <control type="button" id="901"><width>115</width><height>54</height><label>Home</label><font>font13</font><align>center</align><textcolor>FFFFFFFF</textcolor><focusedcolor>FF10B981</focusedcolor><texturenofocus></texturenofocus><texturefocus></texturefocus><animation effect="zoom" start="100" end="110" time="120" center="auto">Focus</animation></control>
            <control type="button" id="908"><width>145</width><height>54</height><label>Discover</label><font>font13</font><align>center</align><textcolor>FFFFFFFF</textcolor><focusedcolor>FF10B981</focusedcolor><texturenofocus></texturenofocus><texturefocus></texturefocus><animation effect="zoom" start="100" end="110" time="120" center="auto">Focus</animation></control>
            <control type="button" id="905"><width>145</width><height>54</height><label>My Lists</label><font>font13</font><align>center</align><textcolor>FFFFFFFF</textcolor><focusedcolor>FF10B981</focusedcolor><texturenofocus></texturenofocus><texturefocus></texturefocus><animation effect="zoom" start="100" end="110" time="120" center="auto">Focus</animation></control>
            <control type="button" id="904"><width>210</width><height>54</height><label>Search</label><font>font13</font><align>center</align><textcolor>FFFFFFFF</textcolor><focusedcolor>FF10B981</focusedcolor><texturenofocus></texturenofocus><texturefocus></texturefocus><animation effect="zoom" start="100" end="110" time="120" center="auto">Focus</animation></control>
            <control type="button" id="902"><width>220</width><height>54</height><label>Debrid Cloud</label><font>font13</font><align>center</align><textcolor>FFFFFFFF</textcolor><focusedcolor>FF10B981</focusedcolor><texturenofocus></texturenofocus><texturefocus></texturefocus><animation effect="zoom" start="100" end="110" time="120" center="auto">Focus</animation></control>
            <control type="button" id="906"><width>185</width><height>54</height><label>Quality: All</label><font>font13</font><align>center</align><textcolor>FFFFFFFF</textcolor><focusedcolor>FF10B981</focusedcolor><texturenofocus></texturenofocus><texturefocus></texturefocus><animation effect="zoom" start="100" end="110" time="120" center="auto">Focus</animation></control>
            <control type="button" id="907"><width>235</width><height>54</height><label>Scraper: Internal</label><font>font13</font><align>center</align><textcolor>FFFFFFFF</textcolor><focusedcolor>FF10B981</focusedcolor><texturenofocus></texturenofocus><texturefocus></texturefocus><animation effect="zoom" start="100" end="110" time="120" center="auto">Focus</animation></control>
            <control type="button" id="909"><width>95</width><height>54</height><label>Exit</label><font>font13</font><align>center</align><textcolor>FFF87171</textcolor><focusedcolor>FFEF4444</focusedcolor><texturenofocus></texturenofocus><texturefocus></texturefocus><animation effect="zoom" start="100" end="110" time="120" center="auto">Focus</animation></control>
        </control>'''

ui = re.sub(r'<control type="grouplist" id="9000">.*?</control>\s*</control>', new_menu_buttons, ui, flags=re.DOTALL)
ui = ui.replace('3.2.2', '3.2.3')

with open(xml_path, 'w', encoding='utf-8', newline='\n') as f:
    f.write(ui)

# อัปเดตเวอร์ชัน 3.2.3 ใน addon.xml, index.html, addons.xml, md5 และแพ็ก zip
for path in ['plugin.video.ryustream/addon.xml', 'index.html']:
    if os.path.exists(path):
        with open(path, 'r', encoding='utf-8') as f:
            c = f.read()
        c = c.replace('3.2.2', '3.2.3')
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(c)

for fn in os.listdir('plugin.video.ryustream'):
    if fn.endswith('.zip'):
        os.remove(os.path.join('plugin.video.ryustream', fn))

with zipfile.ZipFile('plugin.video.ryustream/plugin.video.ryustream-3.2.3.zip', 'w', zipfile.ZIP_DEFLATED) as zf:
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

print("SUCCESS: Added Discover & My Lists buttons to Top Navigation Bar (v3.2.3)!")
