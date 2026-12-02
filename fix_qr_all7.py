import re

py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

# เขียนทับส่วนจัดการคลิกของ TorBox และ MDBList โดยตรง (ไม่พึ่งการเทียบข้อความยาว)
new_tail = '''            elif srv_id == 'torbox':
                web_url = "https://" + "torbox.app/settings"
                qr_dlg = QRAuthDialog("TorBox API Key", web_url, web_url, "SCAN QR -> COPY API KEY")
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
                    self.load_authorize_cards()

            elif srv_id == 'mdblist':
                web_url = "https://" + "mdblist.com"
                qr_dlg = QRAuthDialog("MDBList API Key", web_url, web_url, "SCAN QR -> COPY API KEY")
                qr_dlg.show()
                while not qr_dlg.cancelled:
                    xbmc.sleep(500)
                qr_dlg.close()
                current = ADDON.getSetting(setting_id)
                kb = xbmc.Keyboard(current, "Paste MDBList API Key")
                kb.doModal()
                if kb.isConfirmed():
                    ADDON.setSetting(setting_id, kb.getText().strip())
                    xbmcgui.Dialog().notification('MDBList', 'Saved Successfully!', xbmcgui.NOTIFICATION_INFO, 3000)
                    self.load_authorize_cards()

        except Exception as e:'''

py = re.sub(r'            else(?:if srv_id in|\:).*?        except Exception as e:', new_tail, py, flags=re.DOTALL)

with open(py_path, 'w', encoding='utf-8') as f:
    f.write(py)

# ขยับเวอร์ชันเป็น 2.8.3 ในทุกไฟล์
for path in ['plugin.video.ryustream/addon.xml', 'addons.xml', 'build_all.py', 'index.html']:
    with open(path, 'r', encoding='utf-8') as f:
        c = f.read()
    c = re.sub(r'2\.\d+\.\d+', '2.8.3', c)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("SUCCESS: Enabled QR Code popup for TorBox and MDBList (v2.8.3)!")
