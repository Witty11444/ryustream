import os
import re
import zipfile

py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

# ปรับให้ Real-Debrid ทำงานก่อน และถ้าเจอ infringing_file จะข้ามไปใช้ AllDebrid/Premiumize/TorBox อัตโนมัติ
old_block = '''                if info.get('status') in ('downloading', 'queued', 'magnet_conversion'):
                    xbmcgui.Dialog().notification('Real-Debrid', 'Not cached yet (Downloading to RD cloud)', xbmcgui.NOTIFICATION_WARNING, 5000)
                    return None'''

new_block = '''                if info.get('status') in ('downloading', 'queued', 'magnet_conversion'):
                    xbmcgui.Dialog().notification('Real-Debrid', 'Not cached yet - Trying next Debrid...', xbmcgui.NOTIFICATION_WARNING, 3000)
                    break'''

py = py.replace(old_block, new_block)
py = py.replace(
    "xbmcgui.Dialog().notification('Real-Debrid', str(err_msg), xbmcgui.NOTIFICATION_ERROR, 5000)\n                return None",
    "xbmcgui.Dialog().notification('Real-Debrid', str(err_msg) + ' - Trying next Debrid...', xbmcgui.NOTIFICATION_WARNING, 3000)"
)

with open(py_path, 'w', encoding='utf-8') as f:
    f.write(py)

# ขยับเวอร์ชันเป็น 3.0.7 ในทุกไฟล์
for path in ['plugin.video.ryustream/addon.xml', 'addons.xml', 'index.html', 'plugin.video.ryustream/resources/skins/Default/1080i/ryu_home.xml']:
    if os.path.exists(path):
        with open(path, 'r', encoding='utf-8') as f:
            c = f.read()
        c = re.sub(r'3\.0\.\d+', '3.0.7', c)
        c = c.replace('addon="xbmc.python" version="3.0.7"', 'addon="xbmc.python" version="3.0.0"')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(c)

# แพ็กไฟล์ plugin.video.ryustream-3.0.7.zip ทันที
zip_path = 'plugin.video.ryustream/plugin.video.ryustream-3.0.7.zip'
with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
    for root, dirs, files in os.walk('plugin.video.ryustream'):
        for file in files:
            if file.endswith('.zip'):
                continue
            full_path = os.path.join(root, file)
            rel_path = os.path.relpath(full_path, '.')
            zf.write(full_path, rel_path)

print("SUCCESS: Added Multi-Debrid Auto-Fallback for infringing_file & packaged v3.0.7!")
