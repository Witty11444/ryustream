import re

# 1. อัปเดต default.py: บังคับใส่ TMDb Key, เพิ่ม User-Agent และแสดงสถานะหากดึงข้อมูลไม่สำเร็จ
py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

py = re.sub(r'DEFAULT_TMDB_KEY\s*=.*', 'DEFAULT_TMDB_KEY = "4a4c2835f4cb50a1fdb8cf2d5b16daa7"', py)

old_fetch = """    try:
        res = SESSION.get(f"https://themoviedb.org{endpoint}", params=params, timeout=4).json()
        results = res.get('results', [])
        if results:
            set_cache(cache_key, results)
        return results
    except Exception:
        return []"""

new_fetch = """    try:
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Kodi/21.0'}
        res = SESSION.get(f"https://themoviedb.org{endpoint}", params=params, headers=headers, timeout=8).json()
        results = res.get('results', [])
        if results:
            set_cache(cache_key, results)
        return results
    except Exception as e:
        xbmc.log(f"RyuStream TMDb Error: {str(e)}", xbmc.LOGERROR)
        return []"""

py = py.replace(old_fetch, new_fetch)

# เพิ่ม icon ใน setArt และแจ้งเตือนบนหัวข้อหากโหลดไม่ขึ้น
py = py.replace("li.setArt({'poster': poster, 'thumb': poster, 'fanart': fanart})", "li.setArt({'poster': poster, 'thumb': poster, 'icon': poster, 'fanart': fanart})")
py = py.replace("if list_items:\n            panel.addItems(list_items)\n            self.setFocusId(5000)", "if list_items:\n            panel.addItems(list_items)\n            self.setFocusId(5000)\n        else:\n            self.getControl(103).setLabel('[COLOR red]No items loaded - Check Internet or TMDb Key[/COLOR]')")

with open(py_path, 'w', encoding='utf-8') as f:
    f.write(py)

# 2. อัปเดต ryu_home.xml ให้เรียกใช้ ListItem.Icon เป็นตัวสำรองคู่กับ Poster
xml_path = 'plugin.video.ryustream/resources/skins/Default/1080i/ryu_home.xml'
with open(xml_path, 'r', encoding='utf-8') as f:
    ui = f.read()

ui = ui.replace('$INFO[ListItem.Art(poster)]', '$INFO[ListItem.Icon]')
with open(xml_path, 'w', encoding='utf-8') as f:
    f.write(ui)

# 3. ขยับเวอร์ชันเป็น 2.1.5 ในทุกไฟล์
for path in ['plugin.video.ryustream/addon.xml', 'addons.xml', 'build_all.py', 'index.html']:
    with open(path, 'r', encoding='utf-8') as f:
        c = f.read()
    c = c.replace('2.1.4', '2.1.5')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("SUCCESS: Updated TMDb fetcher, poster art binding, and bumped to v2.1.5!")
