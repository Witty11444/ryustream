import re

# 1. แก้ขนาดโลโก้ใน ryu_home.xml ให้เหลือ 110x110 กึ่งกลางการ์ด (ส่วนปกหนังยังคงเต็มใบ 235x350 เหมือนเดิม)
xml_path = 'plugin.video.ryustream/resources/skins/Default/1080i/ryu_home.xml'
with open(xml_path, 'r', encoding='utf-8') as f:
    ui = f.read()

new_panel_5001 = '''<control type="panel" id="5001">
                    <left>0</left><top>45</top><width>1860</width><height>410</height><orientation>horizontal</orientation><onup>9000</onup><ondown>5002</ondown>
                    <itemlayout width="255" height="400">
                        <control type="image"><left>10</left><top>10</top><width>235</width><height>350</height><texture border="22" colordiffuse="FF0F172A">pill.png</texture></control>
                        <control type="image"><left>10</left><top>10</top><width>235</width><height>350</height><aspectratio>scale</aspectratio><texture>$INFO[ListItem.Art(poster)]</texture></control>
                        <control type="image"><left>72</left><top>125</top><width>110</width><height>110</height><aspectratio>keep</aspectratio><texture>$INFO[ListItem.Art(thumb)]</texture></control>
                        <control type="image"><left>10</left><top>10</top><width>235</width><height>350</height><texture>poster_mask.png</texture></control>
                        <control type="label"><left>10</left><top>365</top><width>235</width><height>30</height><font>font12</font><align>center</align><textcolor>FFE2E8F0</textcolor><label>$INFO[ListItem.Label]</label></control>
                    </itemlayout>
                    <focusedlayout width="255" height="400">
                        <control type="image"><left>3</left><top>3</top><width>249</width><height>364</height><texture border="22" colordiffuse="FF10B981">pill.png</texture></control>
                        <control type="image"><left>10</left><top>10</top><width>235</width><height>350</height><texture border="22" colordiffuse="FF0F172A">pill.png</texture></control>
                        <control type="image"><left>10</left><top>10</top><width>235</width><height>350</height><aspectratio>scale</aspectratio><texture>$INFO[ListItem.Art(poster)]</texture></control>
                        <control type="image"><left>72</left><top>125</top><width>110</width><height>110</height><aspectratio>keep</aspectratio><texture>$INFO[ListItem.Art(thumb)]</texture></control>
                        <control type="image"><left>10</left><top>10</top><width>235</width><height>350</height><texture>poster_mask.png</texture></control>
                        <control type="label"><left>10</left><top>365</top><width>235</width><height>30</height><font>font12</font><align>center</align><textcolor>FF10B981</textcolor><label>[B]$INFO[ListItem.Label][/B]</label></control>
                    </focusedlayout>
                </control>'''

ui = re.sub(r'<control type="panel" id="5001">.*?</control>', new_panel_5001, ui, count=1, flags=re.DOTALL)
with open(xml_path, 'w', encoding='utf-8') as f:
    f.write(ui)

# 2. แก้ default.py ให้แยก poster (หนัง) กับ thumb (โลโก้ 110x110) และเพิ่ม Header ของ Trakt API
py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

py = py.replace("li.setArt({'poster': poster, 'thumb': poster, 'icon': poster, 'fanart': fanart})",
                "li.setArt({'poster': poster, 'thumb': '', 'icon': poster, 'fanart': fanart})")
py = py.replace("li.setArt({'poster': icon_path, 'thumb': icon_path, 'icon': icon_path, 'fanart': ''})",
                "li.setArt({'poster': '', 'thumb': icon_path, 'icon': icon_path, 'fanart': ''})")

old_trakt = '''            elif srv_id == 'trakt':
                url = "https://" + "api." + "trakt.tv/oauth/device/code"
                res = SESSION.post(url, json={'client_id': TRAKT_CLIENT_ID}, timeout=10).json()'''

new_trakt = '''            elif srv_id == 'trakt':
                url = "https://" + "api." + "trakt.tv/oauth/device/code"
                t_headers = {'Content-Type': 'application/json', 'trakt-api-version': '2', 'trakt-api-key': TRAKT_CLIENT_ID}
                r = SESSION.post(url, json={'client_id': TRAKT_CLIENT_ID}, headers=t_headers, timeout=10)
                if not r.ok:
                    xbmcgui.Dialog().notification('Trakt Error', f"HTTP {r.status_code}: Check Trakt Client ID", xbmcgui.NOTIFICATION_ERROR, 5000)
                    return
                res = r.json()'''

py = py.replace(old_trakt, new_trakt)
with open(py_path, 'w', encoding='utf-8') as f:
    f.write(py)

# 3. ขยับเวอร์ชันเป็น 2.8.4 ในทุกไฟล์
for path in ['plugin.video.ryustream/addon.xml', 'addons.xml', 'build_all.py', 'index.html']:
    with open(path, 'r', encoding='utf-8') as f:
        c = f.read()
    c = re.sub(r'2\.\d+\.\d+', '2.8.4', c)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("SUCCESS: Resized brand logos to 110x110 and fixed Trakt QR headers (v2.8.4)!")
