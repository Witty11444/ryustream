import re

MY_TRAKT_CLIENT_ID = "N2uItt-lTlCfWS_6U2j7JlH64nFMzP4AN_zvB1i7bX4"

py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

# 1. แทนที่ TRAKT_CLIENT_ID ด้วยรหัสส่วนตัวของคุณ
py = re.sub(r'TRAKT_CLIENT_ID\s*=\s*".*?"', f'TRAKT_CLIENT_ID = "{MY_TRAKT_CLIENT_ID}"', py)

# 2. บังคับใช้ Header Trakt API v2 ทั้งตอนขอรหัส PIN และตอนตรวจสอบสถานะการสแกน QR Code
old_trakt_block = '''            elif srv_id == 'trakt':'''
new_trakt_block = '''            elif srv_id == 'trakt':
                t_headers = {'Content-Type': 'application/json', 'trakt-api-version': '2', 'trakt-api-key': TRAKT_CLIENT_ID}
                url = "https://" + "api." + "trakt.tv/oauth/device/code"
                r = SESSION.post(url, json={'client_id': TRAKT_CLIENT_ID}, headers=t_headers, timeout=10)
                if not r.ok:
                    xbmcgui.Dialog().notification('Trakt Error', f"HTTP {r.status_code}", xbmcgui.NOTIFICATION_ERROR, 5000)
                    return
                res = r.json()
                dev_code = res.get('device_code', '')
                user_code = res.get('user_code', '')
                ver_url = res.get('verification_url') or ("https://" + "trakt.tv/activate")
                if not dev_code:
                    return
                qr_dlg = QRAuthDialog('Authorize Trakt.tv', f"{ver_url}?code={user_code}", ver_url, user_code)
                qr_dlg.show()
                for _ in range(60):
                    if qr_dlg.cancelled:
                        break
                    xbmc.sleep(3000)
                    tok_url = "https://" + "api." + "trakt.tv/oauth/device/token"
                    tok_res = SESSION.post(tok_url, json={'code': dev_code, 'client_id': TRAKT_CLIENT_ID}, headers=t_headers, timeout=8)
                    if tok_res.status_code == 200:
                        ADDON.setSetting('trakt_token', tok_res.json().get('access_token', ''))
                        qr_dlg.close()
                        xbmcgui.Dialog().notification('Trakt.tv', 'Connected via QR Code!', xbmcgui.NOTIFICATION_INFO, 4000)
                        self.load_authorize_cards()
                        return
                qr_dlg.close()
                return'''

py = py.replace(old_trakt_block, new_trakt_block, 1)

with open(py_path, 'w', encoding='utf-8') as f:
    f.write(py)

# 3. ขยับเวอร์ชันเป็น 2.8.6 ในทุกไฟล์
for path in ['plugin.video.ryustream/addon.xml', 'addons.xml', 'build_all.py', 'index.html']:
    with open(path, 'r', encoding='utf-8') as f:
        c = f.read()
    c = re.sub(r'2\.\d+\.\d+', '2.8.6', c)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("SUCCESS: Updated personal Trakt Client ID and bumped to v2.8.6!")
