full_github_url = "https://" + "witty11444." + "github.io" + "/ryustream/"
full_coffee_url = "https://" + "buymeacoffee.com" + "/ryustream"

with open('index.html', 'r', encoding='utf-8') as f:
    html = f.read()

# 1. แก้ลิงก์วิธีติดตั้ง Kodi จาก https://github.io เป็นลิงก์เต็มของคุณ
html = html.replace('<code>https://github.io</code>', f'<code>{full_github_url}</code>')

# 2. แก้ลิงก์ปุ่ม Buy Me a Coffee ให้เข้าหน้าเพจของคุณโดยตรง (ไม่เด้งไปหน้า Login)
html = html.replace('href="https://buymeacoffee.com"', f'href="{full_coffee_url}"')

with open('index.html', 'w', encoding='utf-8') as f:
    f.write(html)

print("SUCCESS: Fixed GitHub Pages URL & Buy Me a Coffee URL in index.html!")
