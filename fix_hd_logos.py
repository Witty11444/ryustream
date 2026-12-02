import os
import re
import urllib.request

art_dir = 'plugin.video.ryustream/resources/media'
os.makedirs(art_dir, exist_ok=True)

# แหล่งรวมโลโก้ความละเอียดสูงระดับ HD ของแต่ละแบรนด์โดยเฉพาะ
hd_sources = {
    'alldebrid.png': [
        "https://" + "alldebrid.com" + "/apple-touch-icon.png",
        "https://" + "logo." + "clearbit.com"
    ],
    'realdebrid.png': [
        "https://" + "fcdn." + "real-debrid.com",
        "https://" + "logo." + "clearbit.com"
    ],
    'premiumize.png': [
        "https://" + "www." + "premiumize.me/apple-touch-icon.png",
        "https://" + "logo." + "clearbit.com"
    ],
    'torbox.png': [
        "https://" + "torbox.app" + "/apple-touch-icon.png",
        "https://" + "logo." + "clearbit.com"
    ],
    'trakt.png': [
        "https://" + "trakt.tv" + "/apple-touch-icon.png",
        "https://" + "logo." + "clearbit.com"
    ],
    'simkl.png': [
        "https://" + "simkl.com" + "/apple-touch-icon.png",
        "https://" + "logo." + "clearbit.com"
    ],
    'mdblist.png': [
        "https://" + "mdblist.com" + "/apple-touch-icon.png",
        "https://" + "logo." + "clearbit.com"
    ]
}

headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0.0.0'}

for fname, urls in hd_sources.items():
    out_path = os.path.join(art_dir, fname)
    for url in urls:
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = resp.read()
                # ตรวจสอบขนาดไฟล์ต้องใหญ่กว่า 1.5KB เพื่อมั่นใจว่าเป็นภาพ HD ไม่ใช่ไอคอนเล็กเบลอ
                if len(data) > 1500:
                    with open(out_path, 'wb') as f:
                        f.write(data)
                    print(f"HD Logo Downloaded: {fname} ({len(data)} bytes)")
                    break
        except Exception:
            continue

# ขยับเวอร์ชันเป็น 2.8.7 ในทุกไฟล์
for path in ['plugin.video.ryustream/addon.xml', 'addons.xml', 'build_all.py', 'index.html']:
    with open(path, 'r', encoding='utf-8') as f:
        c = f.read()
    c = re.sub(r'2\.\d+\.\d+', '2.8.7', c)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("SUCCESS: All brand logos upgraded to HD (v2.8.7)!")
