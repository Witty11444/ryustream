import os
from PIL import Image, ImageDraw

art_dir = 'plugin.video.ryustream/resources/media'
os.makedirs(art_dir, exist_ok=True)

services_art = {
    'alldebrid.png': ('#0F172A', '#10B981', 'ALLDEBRID', 'Cloud & Magnet'),
    'torbox.png': ('#0F172A', '#3B82F6', 'TORBOX', 'Instant Cloud'),
    'realdebrid.png': ('#0F172A', '#F59E0B', 'REAL-DEBRID', 'Premium Link'),
    'trakt.png': ('#0F172A', '#EF4444', 'TRAKT.TV', 'Watchlist Sync'),
    'simkl.png': ('#0F172A', '#06B6D4', 'SIMKL', 'Anime & TV Track'),
    'mdblist.png': ('#0F172A', '#A855F7', 'MDBLIST', 'Custom Lists')
}

box_outer = (0, 0, 341, 512)
box_inner = (20, 180, 322, 260)

for fname, (bg, accent, title, sub) in services_art.items():
    img = Image.new('RGB', (342, 513), color=bg)
    draw = ImageDraw.Draw(img)
    draw.rectangle(box_outer, outline=accent, width=6)
    draw.rectangle(box_inner, fill=accent)
    draw.text((65, 215), title, fill='#080C14')
    draw.text((85, 290), sub, fill='#E2E8F0')
    img.save(os.path.join(art_dir, fname))

print("SUCCESS: Created all 6 service cards!")
