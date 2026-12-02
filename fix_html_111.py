import re

with open('index.html', 'r', encoding='utf-8', newline='\n') as f:
    html = f.read()

html = re.sub(r'repository\.ryustream-\d+\.\d+\.\d+\.zip', 'repository.ryustream-1.1.1.zip', html)

with open('index.html', 'w', encoding='utf-8', newline='\n') as f:
    f.write(html)

print("SUCCESS: Updated index.html to repository.ryustream-1.1.1.zip!")
