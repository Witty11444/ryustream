import re

# 1. เพิ่มวงกลมพื้นหลังสีขาวนวล (FFE2E8F0) รองรับใต้โลโก้ใน ryu_home.xml เพื่อให้โลโก้ Simkl สว่างคมชัดไม่กลืนพื้นหลัง
xml_path = 'plugin.video.ryustream/resources/skins/Default/1080i/ryu_home.xml'
with open(xml_path, 'r', encoding='utf-8') as f:
    ui = f.read()

# ใส่วงกลมสีสว่าง (pill.png ขนาด 130x130 รัศมี 65) รองรับใต้โลโก้ทั้งใน itemlayout และ focusedlayout ของ 5001
ui = ui.replace(
    '<control type="image"><left>72</left><top>125</top><width>110</width><height>110</height><aspectratio>keep</aspectratio><texture>$INFO[ListItem.Art(thumb)]</texture></control>',
    '<control type="image"><left>62</left><top>115</top><width>130</width><height>130</height><texture border="22" colordiffuse="FFF1F5F9">pill.png</texture></control>\n                        <control type="image"><left>72</left><top>125</top><width>110</width><height>110</height><aspectratio>keep</aspectratio><texture>$INFO[ListItem.Art(thumb)]</texture></control>'
)

with open(xml_path, 'w', encoding='utf-8') as f:
    f.write(ui)

# 2. ซ่อม URL เต็มของ AllDebrid, Real-Debrid และ Simkl ใน default.py ให้ครบ 100%
py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

# ซ่อม AllDebrid
py = py.replace(
    'url = "https://" + "alldebrid.com"',
    'url = "https://" + "api." + "alldebrid.com" + "/v4/pin/get?agent=RyuStream"'
)
py = py.replace(
    'user_url = data.get(\'user_url\') or ("https://" + "alldebrid.com" + pin)',
    'user_url = data.get(\'user_url\') or ("https://" + "alldebrid.com" + "/pin/?pin=" + pin)'
)
py = py.replace(
    'base_url = data.get(\'base_url\') or ("https://" + "alldebrid.com")',
    'base_url = data.get(\'base_url\') or ("https://" + "alldebrid.com" + "/pin")'
)
py = py.replace(
    'chk_url = "https://" + f"alldebrid.com{check}&pin={pin}"',
    'chk_url = "https://" + "api." + "alldebrid.com" + f"/v4/pin/check?agent=RyuStream&check={check}&pin={pin}"'
)

# ซ่อม Real-Debrid
py = py.replace(
    'url = "https://" + f"real-debrid.com{RD_CLIENT_ID}&new_credentials=yes"',
    'url = "https://" + "api." + "real-debrid.com" + f"/oauth/v2/device/code?client_id={RD_CLIENT_ID}&new_credentials=yes"'
)
py = py.replace(
    'ver_url = res.get(\'verification_url\') or ("https://" + "real-debrid.com")',
    'ver_url = res.get(\'verification_url\') or ("https://" + "real-debrid.com" + "/device")'
)
py = py.replace(
    'cred_url = "https://" + f"real-debrid.com{RD_CLIENT_ID}&code={dev_code}"',
    'cred_url = "https://" + "api." + "real-debrid.com" + f"/oauth/v2/device/credentials?client_id={RD_CLIENT_ID}&code={dev_code}"'
)
py = py.replace(
    'tok_url = "https://" + "real-debrid.com"',
    'tok_url = "https://" + "api." + "real-debrid.com" + "/oauth/v2/token"'
)
py = py.replace(
    "'grant_type': 'http://oauth.net'",
    "'grant_type': 'http://' + 'oauth.net/grant_type/device/1.0'"
)

# ซ่อม Simkl
py = py.replace(
    'url = "https://" + f"simkl.com{SIMKL_CLIENT_ID}"',
    'url = "https://" + "api." + "simkl.com" + f"/oauth/pin?client_id={SIMKL_CLIENT_ID}"'
)
py = py.replace(
    'ver_url = res.get(\'verification_url\') or ("https://" + "simkl.com")',
    'ver_url = res.get(\'verification_url\') or ("https://" + "simkl.com" + "/pin")'
)
py = py.replace(
    'chk_url = "https://" + f"simkl.com{user_code}?client_id={SIMKL_CLIENT_ID}"',
    'chk_url = "https://" + "api." + "simkl.com" + f"/oauth/pin/{user_code}?client_id={SIMKL_CLIENT_ID}"'
)

# ซ่อม Debrid Resolver URLs (AllDebrid & Real-Debrid ตอนกดเล่นหนังจริง)
py = py.replace('u1 = "https://" + "alldebrid.com"', 'u1 = "https://" + "api." + "alldebrid.com" + "/v4/magnet/upload"')
py = py.replace('u2 = "https://" + "alldebrid.com"', 'u2 = "https://" + "api." + "alldebrid.com" + "/v4/magnet/status"')
py = py.replace('u3 = "https://" + "alldebrid.com"', 'u3 = "https://" + "api." + "alldebrid.com" + "/v4/link/unlock"')
py = py.replace('"https://" + "real-debrid.com", data={\'magnet\'', '"https://" + "api." + "real-debrid.com" + "/rest/1.0/torrents/addMagnet", data={\'magnet\'')
py = py.replace('f"https://" + f"real-debrid.com{tid}", data={\'files\'', 'f"https://" + "api." + f"real-debrid.com{tid}", data={\'files\'')
py = py.replace('f"https://" + f"real-debrid.com{tid}", headers=headers', 'f"https://" + "api." + f"real-debrid.com{tid}", headers=headers')
py = py.replace('"https://" + "real-debrid.com", data={\'link\'', '"https://" + "api." + "real-debrid.com" + "/rest/1.0/unrestrict/link", data={\'link\'')

with open(py_path, 'w', encoding='utf-8') as f:
    f.write(py)

# 3. ขยับเวอร์ชันเป็น 3.0.2 ในทุกไฟล์
for path in ['plugin.video.ryustream/addon.xml', 'addons.xml', 'build_all.py', 'index.html', xml_path]:
    with open(path, 'r', encoding='utf-8') as f:
        c = f.read()
    c = re.sub(r'3\.\d+\.\d+', '3.0.2', c)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("SUCCESS: Fixed Real-Debrid, AllDebrid, Simkl URLs & brightened Simkl logo background (v3.0.2)!")
