import os
import zipfile
import hashlib
from PIL import Image, ImageDraw

def create_icon(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img = Image.new('RGB', (512, 512), color='#080C14')
    draw = ImageDraw.Draw(img)
    draw.rectangle((20, 20, 492, 492), outline='#10B981', width=12)
    draw.polygon([(195, 150), (195, 310), (345, 230)], fill='#10B981')
    draw.text((215, 360), "RYUSTREAM", fill='#FFFFFF')
    img.save(path, 'PNG')

def create_fanart(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img = Image.new('RGB', (1280, 720), color='#080C14')
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, 355, 1280, 365), fill='#10B981')
    draw.text((585, 310), "RYUSTREAM TURBO", fill='#10B981')
    img.save(path, 'JPEG', quality=90)

create_icon('plugin.video.ryustream/icon.png')
create_fanart('plugin.video.ryustream/fanart.jpg')
create_icon('repository.ryustream/icon.png')

def zip_folder(folder_name, output_zip):
    os.makedirs(os.path.dirname(output_zip) or '.', exist_ok=True)
    with zipfile.ZipFile(output_zip, 'w', zipfile.ZIP_DEFLATED) as zf:
        for root, _, f_list in os.walk(folder_name):
            for file in f_list:
                full_path = os.path.join(root, file)
                if full_path.endswith('.zip'):
                    continue
                rel_path = os.path.relpath(full_path, os.path.dirname(folder_name))
                zf.write(full_path, rel_path)

zip_folder('plugin.video.ryustream', 'plugin.video.ryustream/plugin.video.ryustream-3.0.3.zip')
zip_folder('repository.ryustream', 'repository.ryustream-1.0.0.zip')

with open('addons.xml', 'rb') as f:
    md5_hash = hashlib.md5(f.read()).hexdigest()
with open('addons.xml.md5', 'w', encoding='utf-8') as f:
    f.write(md5_hash)

print("SUCCESS: Created icons, both zip files, and addons.xml.md5!")
