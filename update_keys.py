TMDB_KEY = "4a4c2835f4cb50a1fdb8cf2d5b16daa7"
GITHUB_USER = "witty11444"

# 1. ใส่รหัส TMDb API Key ลงใน plugin.video.ryustream/default.py
with open('plugin.video.ryustream/default.py', 'r', encoding='utf-8') as f:
    py_content = f.read()

py_content = py_content.replace('DEFAULT_TMDB_KEY = ""', f'DEFAULT_TMDB_KEY = "{TMDB_KEY}"')
with open('plugin.video.ryustream/default.py', 'w', encoding='utf-8') as f:
    f.write(py_content)

# 2. ใส่ชื่อบัญชี GitHub ลงใน addons.xml และ repository.ryustream/addon.xml
for xml_path in ['addons.xml', 'repository.ryustream/addon.xml']:
    with open(xml_path, 'r', encoding='utf-8') as f:
        xml_content = f.read()
    xml_content = xml_content.replace('YOUR_GITHUB_USERNAME', GITHUB_USER)
    with open(xml_path, 'w', encoding='utf-8') as f:
        f.write(xml_content)

print("SUCCESS: Updated TMDb API Key and GitHub username (witty11444)!")
