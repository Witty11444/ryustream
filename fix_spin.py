# 1. แก้ปัญหาวงล้อหมุนวนค้างตอนเปิดหน้าต่าง WindowXML ใน default.py
with open('plugin.video.ryustream/default.py', 'r', encoding='utf-8') as f:
    py = f.read()

old_router_head = """    if action is None:
        if not get_tmdb_key():
            ADDON.openSettings()
            return
        ui = RyuHomeWindow('ryu_home.xml', ADDON_PATH, 'Default', '1080i')
        ui.doModal()
        del ui"""

new_router_head = """    if action is None:
        xbmc.executebuiltin('Dialog.Close(busydialog)')
        xbmc.executebuiltin('Dialog.Close(busydialognocancel)')
        if not get_tmdb_key():
            ADDON.openSettings()
            return
        ui = RyuHomeWindow('ryu_home.xml', ADDON_PATH, 'default', '1080i')
        ui.doModal()
        del ui"""

py = py.replace(old_router_head, new_router_head)

# เพิ่มการปิดวงล้อหมุนใน onInit ด้วยเพื่อความชัวร์ 100%
py = py.replace("def onInit(self):\n", "def onInit(self):\n        xbmc.executebuiltin('Dialog.Close(busydialog)')\n        xbmc.executebuiltin('Dialog.Close(busydialognocancel)')\n")

with open('plugin.video.ryustream/default.py', 'w', encoding='utf-8') as f:
    f.write(py)

# 2. ขยับเวอร์ชันเป็น 2.1.3 ในทุกไฟล์
for path in ['plugin.video.ryustream/addon.xml', 'addons.xml', 'build_all.py', 'index.html']:
    with open(path, 'r', encoding='utf-8') as f:
        c = f.read()
    c = c.replace('2.1.2', '2.1.3')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("SUCCESS: Fixed busy spinner issue and bumped version to 2.1.3!")
