import re

py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

# เปลี่ยน MDBList ให้ใช้ Device OAuth Flow (QR Code + PIN อัตโนมัติ) ส่วน TorBox ใช้ QR พาไปหน้า Settings + วางคีย์
old_block = '''            elif srv_id in ('torbox', 'mdblist'):
                web_url = "https://" + ("torbox.app/settings" if srv_id == 'torbox' else "mdblist.com")
                qr_dlg = QRAuthDialog(f"Get {name} API Key", web_url, web_url, "COPY API KEY ON PHONE")
                qr_dlg.show()
                while not qr_dlg.cancelled:
                    xbmc.sleep(500)
                qr_dlg.close()
                current = ADDON.getSetting(setting_id)
                kb = xbmc.Keyboard(current, f"Paste {name} API Key")
                kb.doModal()
                if kb.isConfirmed():
                    ADDON.setSetting(setting_id, kb.getText().strip())
                    xbmcgui.Dialog().notification(name, 'Saved Successfully!', xbmcgui.NOTIFICATION_INFO, 3000)
                    self.load_authorize_cards()'''

new_block = '''            elif srv_id == 'mdblist':
                url = "https://" + "api." + "mdblist.com"
                res = SESSION.post(url, json={'client_id': 'ryustream'}, timeout=10).json()
                dev_code = res.get('device_code', '')
                user_code = res.get('user_code', '')
                ver_url = res.get('verification_url') or ("https://" + "mdblist.com")
                direct_url = res.get('verification_url_complete') or f"{ver_url}?code={user_code}"
                if not dev_code:
                    xbmcgui.Dialog().notification('MDBList', 'Could not get device code', xbmcgui.NOTIFICATION_ERROR, 4000)
                    return
                qr_dlg = QRAuthDialog('Authorize MDBList.com', direct_url, ver_url, user_code)
                qr_dlg.show()
                for _ in range(60):
                    if qr_dlg.cancelled:
                        break
                    xbmc.sleep(3000)
                    tok_url = "https://" + "api." + "mdblist.com"
                    tok_res = SESSION.post(tok_url, json={'code': dev_code, 'client_id': 'ryustream'}, timeout=8)
                    if tok_res.status_code == 200:
                        token = tok_res.json().get('access_token') or tok_res.json().get('api_key', '')
                        if token:
                            ADDON.setSetting('mdblist_apikey', token)
                            qr_dlg.close()
                            xbmcgui.Dialog().notification('MDBList.com', 'Connected via QR Code!', xbmcgui.NOTIFICATION_INFO, 4000)
                            self.load_authorize_cards()
                            return
                qr_dlg.close()

            elif srv_id == 'torbox':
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

py = py.replace(old_block, new_block)

with open(py_path, 'w', encoding='utf-8') as f:
    f.write(py)

# ขยับเวอร์ชันเป็น 2.8.1 ในทุกไฟล์
for path in ['plugin.video.ryustream/addon.xml', 'addons.xml', 'build_all.py', 'index.html']:
    with open(path, 'r', encoding='utf-8') as f:
        c = f.read()
    c = re.sub(r'2\.\d+\.\d+', '2.8.1', c)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("SUCCESS: Upgraded MDBList to full QR Code + Device PIN OAuth (v2.8.1)!")
