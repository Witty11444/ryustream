with open('index.html', 'r', encoding='utf-8') as f:
    html = f.read()

for old_v in ('1.0.0', '1.0.1', '1.0.2', '1.0.3'):
    html = html.replace(f'repository.ryustream-{old_v}.zip', 'repository.ryustream-1.0.4.zip')

with open('index.html', 'w', encoding='utf-8') as f:
    f.write(html)

print("SUCCESS: Updated index.html links to repository.ryustream-1.0.4.zip!")
