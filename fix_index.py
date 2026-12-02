with open('index.html', 'r', encoding='utf-8') as f:
    html = f.read()

# แทรกลิงก์มาตรฐานให้ Kodi อ่านรายชื่อไฟล์ .zip ได้ 100%
kodi_links = '''
    <div class="card">
        <h2>Direct File Index (สำหรับ Kodi File Manager)</h2>
        <ul>
            <li><a href="repository.ryustream-1.0.0.zip" style="color: #fbbf24;">repository.ryustream-1.0.0.zip</a></li>
            <li><a href="plugin.video.ryustream/plugin.video.ryustream-2.1.0.zip" style="color: #fbbf24;">plugin.video.ryustream-2.1.0.zip</a></li>
        </ul>
    </div>
'''

if 'Direct File Index' not in html:
    html = html.replace('<div class="footer">', kodi_links + '\n    <div class="footer">')
    with open('index.html', 'w', encoding='utf-8') as f:
        f.write(html)

print("SUCCESS: Updated index.html for Kodi compatibility!")
