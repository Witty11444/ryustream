import re

py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

# 1. ปิดแจ้งเตือน SSL warning และเพิ่ม verify=False + โชว์ข้อความ Error จริงบนหน้าจอ
if 'import urllib3' not in py:
    py = 'import urllib3\nurllib3.disable_warnings()\n' + py

# บังคับใส่ TMDb Key และเปลี่ยน SESSION.get ให้ข้าม SSL check (แก้ปัญหา SSL หมดอายุใน Kodi)
py = re.sub(r'DEFAULT_TMDB_KEY\s*=.*', 'DEFAULT_TMDB_KEY = "4a4c2835f4cb50a1fdb8cf2d5b16daa7"', py)
py = py.replace('SESSION.get(', 'SESSION.get(verify=False, ')
py = py.replace('SESSION.post(', 'SESSION.post(verify=False, ')

# แสดง Error จริงบนแถบหัวข้อหากยังโหลดไม่ขึ้น
old_err = """    except Exception as e:
        xbmc.log(f"RyuStream TMDb Error: {str(e)}", xbmc.LOGERROR)
        return []"""

new_err = """    except Exception as e:
        xbmcgui.Dialog().notification("TMDb Error", str(e), xbmcgui.NOTIFICATION_ERROR, 8000)
        return []"""

py = py.replace(old_err, new_err)

with open(py_path, 'w', encoding='utf-8') as f:
    f.write(py)

# 2. ขยับเวอร์ชันเป็น 2.1.6
for path in ['plugin.video.ryustream/addon.xml', 'addons.xml', 'build_all.py', 'index.html']:
    with open(path, 'r', encoding='utf-8') as f:
        c = f.read()
    c = c.replace('2.1.5', '2.1.6')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("SUCCESS: Added SSL bypass, real error popup, and bumped to v2.1.6!")
