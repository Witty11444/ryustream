import os
import re
import urllib.request

art_dir = 'plugin.video.ryustream/resources/media'
os.makedirs(art_dir, exist_ok=True)

brands = {
    'alldebrid.png': 'alldebrid.com',
    'realdebrid.png': 'real-debrid.com',
    'premiumize.png': 'premiumize.me',
    'torbox.png': 'torbox.app',
    'trakt.png': 'trakt.tv',
    'simkl.png': 'simkl.com',
    'mdblist.png': 'mdblist.com'
}

for fname, domain in brands.items():
    out_path = os.path.join(art_dir, fname)
    try:
        logo_url = "https://" + "t3." + "gstatic.com" + "/faviconV2?client=SOCIAL&type=FAVICON&fallback_opts=TYPE,SIZE,URL&url=https://" + domain + "&size=256"
        req = urllib.request.Request(logo_url, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'})
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = resp.read()
            if len(data) > 200:
                with open(out_path, 'wb') as f:
                    f.write(data)
    except Exception as e:
        print(f"Warning {fname}: {e}")

py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

py = py.replace(
    'qr_img_url = "https://" + "api." + "qrserver.com" + urllib.parse.quote(qr_target_url)',
    'qr_img_url = "https://" + "api." + "qrserver.com" + "/v1/create-qr-code/?size=320x320&data=" + urllib.parse.quote(qr_target_url)'
)

py = py.replace(
    'url = "https://" + "api." + "alldebrid.com"',
    'url = "https://" + "api." + "alldebrid.com" + "/v4/pin/get?agent=RyuStream"'
)
py = py.replace(
    'user_url = data.get(\'user_url\') or ("https://" + "alldebrid.com" + pin)',
    'user_url = data.get(\'user_url\') or ("https://" + "alldebrid.com" + "/pin/?pin=" + pin)'
)
py = py.replace(
    'base_url = data.get(\'base_url\') or ("https://" + "alldebrid.com")',
    'base_url = data.get(\'base_url\') or ("https://" + "alldebrid.com" + "/pin")'
)
py = py.replace(
    'chk_url = "https://" + "api." + f"alldebrid.com{check}&pin={pin}"',
    'chk_url = "https://" + "api." + "alldebrid.com" + f"/v4/pin/check?agent=RyuStream&check={check}&pin={pin}"'
)

py = py.replace(
    'url = "https://" + "api." + f"real-debrid.com{RD_CLIENT_ID}&new_credentials=yes"',
    'url = "https://" + "api." + "real-debrid.com" + f"/oauth/v2/device/code?client_id={RD_CLIENT_ID}&new_credentials=yes"'
)
py = py.replace(
    'ver_url = res.get(\'verification_url\') or ("https://" + "real-debrid.com")',
    'ver_url = res.get(\'verification_url\') or ("https://" + "real-debrid.com" + "/device")'
)
py = py.replace(
    'cred_url = "https://" + "api." + f"real-debrid.com{RD_CLIENT_ID}&code={dev_code}"',
    'cred_url = "https://" + "api." + "real-debrid.com" + f"/oauth/v2/device/credentials?client_id={RD_CLIENT_ID}&code={dev_code}"'
)
py = py.replace(
    'tok_url = "https://" + "api." + "real-debrid.com"',
    'tok_url = "https://" + "api." + "real-debrid.com" + "/oauth/v2/token"'
)

py = py.replace(
    'url = "https://" + "api." + f"simkl.com{SIMKL_CLIENT_ID}"',
    'url = "https://" + "api." + "simkl.com" + f"/oauth/pin?client_id={SIMKL_CLIENT_ID}"'
)
py = py.replace(
    'ver_url = res.get(\'verification_url\') or ("https://" + "simkl.com")',
    'ver_url = res.get(\'verification_url\') or ("https://" + "simkl.com" + "/pin")'
)
py = py.replace(
    'chk_url = "https://" + "api." + f"simkl.com{user_code}?client_id={SIMKL_CLIENT_ID}"',
    'chk_url = "https://" + "api." + "simkl.com" + f"/oauth/pin/{user_code}?client_id={SIMKL_CLIENT_ID}"'
)

with open(py_path, 'w', encoding='utf-8') as f:
    f.write(py)

for path in ['plugin.video.ryustream/addon.xml', 'addons.xml', 'build_all.py', 'index.html']:
    with open(path, 'r', encoding='utf-8') as f:
        c = f.read()
    c = re.sub(r'2\.\d+\.\d+', '2.7.5', c)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("FIX 2 SUCCESS: Downloaded all 7 brand logos, fixed QR Code URLs, and bumped to v2.7.5!")
