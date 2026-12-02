import re

# 1. ปรับเมนูด้านบนใน ryu_home.xml ให้ตัวหนังสือสีขาวล้วน (FFFFFFFF) และซ่อนกรอบทั้งหมด (<texturefocus></texturefocus>)
xml_path = 'plugin.video.ryustream/resources/skins/Default/1080i/ryu_home.xml'
with open(xml_path, 'r', encoding='utf-8') as f:
    ui = f.read()

old_menu = '''        <control type="grouplist" id="9000">
            <left>350</left><top>18</top><width>1350</width><height>54</height><orientation>horizontal</orientation><itemgap>20</itemgap><ondown>5001</ondown>
            <control type="button" id="901"><width>130</width><height>54</height><label>Search</label><font>font13</font><align>center</align><textcolor>FFCBD5E1</textcolor><focusedcolor>FF10B981</focusedcolor><texturenofocus></texturenofocus><texturefocus border="2" colordiffuse="FF10B981">white.png</texturefocus></control>
            <control type="button" id="904"><width>230</width><height>54</height><label>Catalogs &amp; Anime</label><font>font13</font><align>center</align><textcolor>FFCBD5E1</textcolor><focusedcolor>FF10B981</focusedcolor><texturenofocus></texturenofocus><texturefocus border="2" colordiffuse="FF10B981">white.png</texturefocus></control>
            <control type="button" id="902"><width>270</width><height>54</height><label>Debrid Cloud (Authorize)</label><font>font13</font><align>center</align><textcolor>FFCBD5E1</textcolor><focusedcolor>FF10B981</focusedcolor><texturenofocus></texturenofocus><texturefocus border="2" colordiffuse="FF10B981">white.png</texturefocus></control>
            <control type="button" id="906"><width>210</width><height>54</height><label>Quality: All</label><font>font13</font><align>center</align><textcolor>FFFBBF24</textcolor><focusedcolor>FF10B981</focusedcolor><texturenofocus></texturenofocus><texturefocus border="2" colordiffuse="FF10B981">white.png</texturefocus></control>
            <control type="button" id="909"><width>100</width><height>54</height><label>Exit</label><font>font13</font><align>center</align><textcolor>FFF87171</textcolor><focusedcolor>FFEF4444</focusedcolor><texturenofocus></texturenofocus><texturefocus border="2" colordiffuse="FFEF4444">white.png</texturefocus></control>
        </control>'''

new_menu = '''        <control type="grouplist" id="9000">
            <left>350</left><top>18</top><width>1350</width><height>54</height><orientation>horizontal</orientation><itemgap>24</itemgap><ondown>5001</ondown>
            <control type="button" id="901"><width>130</width><height>54</height><label>Search</label><font>font13</font><align>center</align><textcolor>FFFFFFFF</textcolor><focusedcolor>FF10B981</focusedcolor><texturenofocus></texturenofocus><texturefocus></texturefocus></control>
            <control type="button" id="904"><width>230</width><height>54</height><label>Catalogs &amp; Anime</label><font>font13</font><align>center</align><textcolor>FFFFFFFF</textcolor><focusedcolor>FF10B981</focusedcolor><texturenofocus></texturenofocus><texturefocus></texturefocus></control>
            <control type="button" id="902"><width>270</width><height>54</height><label>Debrid Cloud (Authorize)</label><font>font13</font><align>center</align><textcolor>FFFFFFFF</textcolor><focusedcolor>FF10B981</focusedcolor><texturenofocus></texturenofocus><texturefocus></texturefocus></control>
            <control type="button" id="906"><width>210</width><height>54</height><label>Quality: All</label><font>font13</font><align>center</align><textcolor>FFFFFFFF</textcolor><focusedcolor>FF10B981</focusedcolor><texturenofocus></texturenofocus><texturefocus></texturefocus></control>
            <control type="button" id="909"><width>100</width><height>54</height><label>Exit</label><font>font13</font><align>center</align><textcolor>FFFFFFFF</textcolor><focusedcolor>FFEF4444</focusedcolor><texturenofocus></texturenofocus><texturefocus></texturefocus></control>
        </control>'''

ui = ui.replace(old_menu, new_menu)
with open(xml_path, 'w', encoding='utf-8') as f:
    f.write(ui)

# 2. ขยับเวอร์ชันเป็น 2.7.6 ในทุกไฟล์
for path in ['plugin.video.ryustream/addon.xml', 'addons.xml', 'build_all.py', 'index.html']:
    with open(path, 'r', encoding='utf-8') as f:
        c = f.read()
    c = re.sub(r'2\.\d+\.\d+', '2.7.6', c)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("SUCCESS: Updated top menu to pure white text with color highlight on focus (v2.7.6)!")
