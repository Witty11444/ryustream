import os
import re
import ast
import hashlib
import zipfile

py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

# เขียนทับเมธอด load_authorize_cards เดิมให้กระจายการ์ดลง 2 แถว (5001 และ 5002) เห็นครบ 8 ใบพร้อมกัน
two_row_auth_code = '''    def load_authorize_cards(self):
        media_dir = os.path.join(ADDON_PATH, 'resources', 'skins', 'Default', 'media')

        def make_card(srv_id, name, setting_id, img_name, is_key=False):
            val = ADDON.getSetting(setting_id).strip()
            status = "CONNECTED" if val else ("Enter API Key" if is_key else "Scan QR Code")
            icon_p = os.path.join(media_dir, img_name)
            li = xbmcgui.ListItem(label=name, label2=status)
            li.setProperty('srv_id', srv_id)
            li.setProperty('srv_name', name)
            li.setProperty('setting_id', setting_id)
            li.setProperty('plot', f"{name} — Status: {status}")
            li.setArt({'poster': icon_p, 'thumb': icon_p, 'icon': icon_p})
            return li

        # แถวที่ 1 (5001): Debrid Cloud Providers (4 การ์ดหลัก)
        row1_cards = [
            make_card('alldebrid', 'AllDebrid', 'ad_apikey', 'brand_alldebrid.png'),
            make_card('realdebrid', 'Real-Debrid', 'rd_token', 'brand_realdebrid.png'),
            make_card('torbox', 'TorBox', 'tb_apikey', 'brand_torbox.png'),
            make_card('premiumize', 'Premiumize', 'pm_apikey', 'brand_premiumize.png')
        ]

        # แถวที่ 2 (5002): Watchlist Sync & Buy Me a Coffee (4 การ์ดเห็นพร้อมกันทันที)
        row2_cards = [
            make_card('trakt', 'Trakt', 'trakt_token', 'brand_trakt.png'),
            make_card('simkl', 'Simkl', 'simkl_token', 'brand_simkl.png'),
            make_card('mdblist', 'MDBList', 'mdblist_apikey', 'brand_mdblist.png', is_key=True),
            make_card('coffee', 'Support RyuStream', 'coffee_supporter', 'brand_coffee.png')
        ]

        self.getControl(103).setLabel("Debrid Cloud Providers  •  Scan QR Code to Authorize")
        p1 = self.getControl(5001)
        p1.reset()
        p1.addItems(row1_cards)

        self.getControl(104).setLabel("Watchlist Sync (Trakt • Simkl • MDBList)  &  Support RyuStream")
        p2 = self.getControl(5002)
        p2.reset()
        p2.addItems(row2_cards)

        # ซ่อนแถวที่ 3 (5003) ชั่วคราวเพื่อให้โฟกัสอยู่แค่ 2 แถวนี้สะอาดตา
        self.getControl(105).setLabel("")
        self.getControl(5003).reset()
        self.setFocusId(5001)
'''

py = re.sub(r'    def load_authorize_cards\(self\):.*?(?=\n    def handle_auth_click)', two_row_auth_code + '\n', py, flags=re.DOTALL)

# ตรวจสอบไวยากรณ์ (Syntax) ให้ผ่าน 100% ก่อนบันทึก
ast.parse(py)
with open(py_path, 'w', encoding='utf-8', newline='\n') as f:
    f.write(py.strip() + '\n')

# อัปเดตเวอร์ชันเป็น 3.3.3 ใน addon.xml, ryu_home.xml, index.html (ล็อก xbmc.python="3.0.0")
for path in ['plugin.video.ryustream/addon.xml', 'index.html', 'plugin.video.ryustream/resources/skins/Default/1080i/ryu_home.xml']:
    if os.path.exists(path):
        with open(path, 'r', encoding='utf-8') as f:
            c = f.read()
        c = re.sub(r'3\.3\.\d+', '3.3.3', c)
        c = re.sub(r'(<import\s+addon="xbmc\.python"[^>]*version=")[^"]+(")', r'\g<1>3.0.0\g<2>', c)
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(c)

# ลบ zip เก่าและแพ็ก plugin.video.ryustream-3.3.3.zip ใหม่
for fn in os.listdir('plugin.video.ryustream'):
    if fn.endswith('.zip'):
        os.remove(os.path.join('plugin.video.ryustream', fn))

with zipfile.ZipFile('plugin.video.ryustream/plugin.video.ryustream-3.3.3.zip', 'w', zipfile.ZIP_DEFLATED) as zf:
    for root, dirs, files in os.walk('plugin.video.ryustream'):
        for file in files:
            if not file.endswith('.zip'):
                rel = os.path.relpath(os.path.join(root, file), '.').replace('\\', '/')
                zf.write(os.path.join(root, file), rel)

# สร้าง addons.xml และ addons.xml.md5 ใหม่ (v3.3.3)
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

print(f"SUCCESS: Built v3.3.3 with 2-Row Debrid Cloud & Support layout (MD5: {md5_hex})!")
