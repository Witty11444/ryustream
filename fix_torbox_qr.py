import re

py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

old_torbox = '''            elif srv_id == 'torbox':
                web_url = "https://" + "torbox.app/settings"
                qr_dlg = QRAuthDialog("Get TorBox API Key", web_url, web_url, "COPY API KEY ON PHONE")
                qr_dlg.show()
                while not qr_dlg.cancelled:
                    xbmc.sleep(500)
                qr_dlg.close()
                current = ADDON.getSetting(setting_id)
                kb = xbmc.Keyboard(current, "Paste TorBox API Key")
                kb.doModal()
                if kb.isConfirmed():
                    ADDON.setSetting(setting_id, kb.getText().strip())
                    xbmcgui.Dialog().notification('TorBox', 'Saved Successfully!', xbmcgui.NOTIFICATION_INFO, 3000)
                    self.load_authorize_cards()'''

new_torbox = '''            elif srv_id == 'torbox':
                url = "https://" + "api." + "torbox.app/v1/api/user/auth/device/code"
                res = SESSION.get(url, params={'app': 'RyuStream'}, timeout=10).json()
                data = res.get('data', dict())
                dev_code = data.get('device_code', '')
                user_code = data.get('user_code') or data.get('code', '')
                ver_url = data.get('verification_uri') or ("https://" + "torbox.app/device")
                direct_url = data.get('verification_uri_complete') or f"{ver_url}?code={user_code}"
                if not dev_code:
                    xbmcgui.Dialog().notification('TorBox', 'Could not get device code', xbmcgui.NOTIFICATION_ERROR, 4000)
                    return
                qr_dlg = QRAuthDialog('Authorize TorBox', direct_url, ver_url, user_code)
                qr_dlg.show()
                for _ in range(60):
                    if qr_dlg.cancelled:
                        break
                    xbmc.sleep(3000)
                    tok_url = "https://" + "api." + "torbox.app/v1/api/user/auth/device/token"
                    tok_res = SESSION.post(tok_url, json={'device_code': dev_code}, timeout=8)
                    if tok_res.status_code == 200:
                        tok_data = tok_res.json().get('data', dict())
                        apikey = tok_data.get('access_token') or tok_data.get('api_key', '')
                        if apikey:
                            ADDON.setSetting('tb_apikey', apikey)
                            qr_dlg.close()
                            xbmcgui.Dialog().notification('TorBox', 'Connected via QR Code!', xbmcgui.NOTIFICATION_INFO, 4000)
                            self.load_authorize_cards()
                            return
                qr_dlg.close()'''

py = py.replace(old_torbox, new_torbox)

with open(py_path, 'w', encoding='utf-8') as f:
    f.write(py)

for path in ['plugin.video.ryustream/addon.xml', 'addons.xml', 'build_all.py', 'index.html']:
    with open(path, 'r', encoding='utf-8') as f:
        c = f.read()
    c = re.sub(r'2\.\d+\.\d+', '2.8.2', c)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("SUCCESS: Upgraded TorBox to full QR Code + Device PIN Auth (v2.8.2)!")
