import re

xml_path = 'plugin.video.ryustream/resources/skins/Default/1080i/ryu_home.xml'
with open(xml_path, 'r', encoding='utf-8') as f:
    ui = f.read()

# เปลี่ยนปุ่มเมนูด้านบนทั้งหมดให้เป็นสีขาว (FFFFFFFF) และเปลี่ยนเป็นสีเทาเงิน (FFCBD5E1) + ขยาย 110% เมื่อชี้
new_grouplist = '''        <control type="grouplist" id="9000">
            <left>350</left><top>18</top><width>1360</width><height>54</height><orientation>horizontal</orientation><itemgap>20</itemgap><ondown>5001</ondown>
            <control type="button" id="901"><width>140</width><height>54</height><label>Search</label><font>font13</font><align>center</align><textcolor>FFFFFFFF</textcolor><focusedcolor>FFCBD5E1</focusedcolor><texturenofocus></texturenofocus><texturefocus></texturefocus><animation effect="zoom" start="100" end="110" time="120" center="auto">Focus</animation></control>
            <control type="button" id="904"><width>240</width><height>54</height><label>Catalogs &amp; Anime</label><font>font13</font><align>center</align><textcolor>FFFFFFFF</textcolor><focusedcolor>FFCBD5E1</focusedcolor><texturenofocus></texturenofocus><texturefocus></texturefocus><animation effect="zoom" start="100" end="110" time="120" center="auto">Focus</animation></control>
            <control type="button" id="902"><width>290</width><height>54</height><label>Debrid Cloud (Authorize)</label><font>font13</font><align>center</align><textcolor>FFFFFFFF</textcolor><focusedcolor>FFCBD5E1</focusedcolor><texturenofocus></texturenofocus><texturefocus></texturefocus><animation effect="zoom" start="100" end="110" time="120" center="auto">Focus</animation></control>
            <control type="button" id="906"><width>220</width><height>54</height><label>Quality: All</label><font>font13</font><align>center</align><textcolor>FFFFFFFF</textcolor><focusedcolor>FFCBD5E1</focusedcolor><texturenofocus></texturenofocus><texturefocus></texturefocus><animation effect="zoom" start="100" end="110" time="120" center="auto">Focus</animation></control>
            <control type="button" id="909"><width>110</width><height>54</height><label>Exit</label><font>font13</font><align>center</align><textcolor>FFFFFFFF</textcolor><focusedcolor>FFF87171</focusedcolor><texturenofocus></texturenofocus><texturefocus></texturefocus><animation effect="zoom" start="100" end="110" time="120" center="auto">Focus</animation></control>
        </control>'''

ui = re.sub(r'<control type="grouplist" id="9000">.*?</control>\s*<control type="label" id="102">', new_grouplist.strip() + '\n        <control type="label" id="102">', ui, flags=re.DOTALL)

with open(xml_path, 'w', encoding='utf-8') as f:
    f.write(ui)

for path in ['plugin.video.ryustream/addon.xml', 'addons.xml', 'build_all.py', 'index.html']:
    with open(path, 'r', encoding='utf-8') as f:
        c = f.read()
    c = re.sub(r'2\.\d+\.\d+', '2.7.9', c)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("SUCCESS: Updated top menu to Silver-Grey focus + 110% zoom (v2.7.9)!")
