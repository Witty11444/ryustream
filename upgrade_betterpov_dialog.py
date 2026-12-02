import os
import re
import zipfile

py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

# แทนที่คลาส ScraperProgressDialog เดิมด้วยหน้าต่างแบบ BetterPOV (มีพื้นหลัง Fanart + โปสเตอร์ + ตาราง 4K/1080p/720p + Progress Bar)
betterpov_dialog = '''class ScraperProgressDialog(xbmcgui.WindowDialog):
    def __init__(self, title, poster_url='', fanart_url=''):
        super().__init__()
        self.cancelled = False
        white_tex = os.path.join(ADDON_PATH, 'resources', 'skins', 'Default', 'media', 'white.png')
        pill_tex = os.path.join(ADDON_PATH, 'resources', 'skins', 'Default', 'media', 'pill.png')
        logo_tex = os.path.join(ADDON_PATH, 'resources', 'skins', 'Default', 'media', 'ryu_logo.png')

        # 1. ภาพพื้นหลัง Fanart ของหนังเรื่องนั้นเต็มจอ (สไตล์ BetterPOV) + ฟิล์มมืดอ่านตัวหนังสือง่าย
        self.addControl(xbmcgui.ControlImage(0, 0, 1280, 720, white_tex, colorDiffuse='FF080C14'))
        if fanart_url:
            self.addControl(xbmcgui.ControlImage(0, 0, 1280, 720, fanart_url, aspectRatio=0))
        self.addControl(xbmcgui.ControlImage(0, 0, 1280, 720, white_tex, colorDiffuse='CC080C14'))

        # 2. กล่องการ์ดโปร่งแสงตรงกลางหน้าจอ
        self.addControl(xbmcgui.ControlImage(190, 130, 900, 460, pill_tex, colorDiffuse='E60F172A'))

        # 3. โปสเตอร์หนังด้านซ้าย + โลโก้ RyuStream มุมขวาบนของการ์ด
        if poster_url:
            self.addControl(xbmcgui.ControlImage(225, 165, 240, 360, poster_url, aspectRatio=1))
        if os.path.exists(logo_tex):
            self.addControl(xbmcgui.ControlImage(1015, 155, 45, 45, logo_tex, aspectRatio=1))

        # 4. ชื่อเรื่อง + หัวข้อสถานะการ Scrape
        self.addControl(xbmcgui.ControlLabel(495, 165, 510, 42, f"[B]{title}[/B]", font='font14', textColor='FFFFFFFF'))
        self.addControl(xbmcgui.ControlLabel(495, 210, 510, 30, "RYUSTREAM SCRAPER ENGINE", font='font12', textColor='FF10B981'))

        # 5. ตารางนับจำนวนไฟล์แยกตามความละเอียดแบบ BetterPOV (4K | 1080p | 720p | Total)
        self.addControl(xbmcgui.ControlImage(495, 255, 550, 75, pill_tex, colorDiffuse='FF1E293B'))
        self.lbl_counts = xbmcgui.ControlLabel(505, 272, 530, 40, "[B]4K: 0    |    1080p: 0    |    720p: 0    |    TOTAL: 0[/B]", font='font13', textColor='FFFBBF24', alignment=2)
        self.addControl(self.lbl_counts)

        # 6. รายชื่อ Scraper ที่กำลังวิ่งทำงานแบบเรียลไทม์
        self.lbl_status = xbmcgui.ControlLabel(495, 355, 550, 35, "Connecting to Internal & External Scrapers...", font='font13', textColor='FFE2E8F0')
        self.addControl(self.lbl_status)

        # 7. หลอด Progress Bar ขนาดใหญ่สไตล์ BetterPOV
        self.addControl(xbmcgui.ControlImage(495, 410, 550, 26, white_tex, colorDiffuse='FF1E293B'))
        self.bar_fill = xbmcgui.ControlImage(495, 410, 12, 26, white_tex, colorDiffuse='FF10B981')
        self.addControl(self.bar_fill)

        self.lbl_pct = xbmcgui.ControlLabel(495, 450, 550, 30, "0%   •   Press ESC or Back to Cancel", font='font12', textColor='FF94A3B8')
        self.addControl(self.lbl_pct)

    def update_progress(self, pct, status_text, sources):
        self.lbl_status.setLabel(status_text)
        c_4k = sum(1 for s in sources if '2160p' in s['label'].lower() or '4k' in s['label'].lower())
        c_1080 = sum(1 for s in sources if '1080p' in s['label'].lower())
        c_720 = sum(1 for s in sources if '720p' in s['label'].lower())
        self.lbl_counts.setLabel(f"[B]4K: {c_4k}    |    1080p: {c_1080}    |    720p: {c_720}    |    TOTAL: {len(sources)}[/B]")
        fill_w = max(12, int(550 * (min(100, pct) / 100.0)))
        self.bar_fill.setWidth(fill_w)
        self.lbl_pct.setLabel(f"{int(pct)}%   •   Press ESC or Back to Cancel")

    def onAction(self, action):
        if action.getId() in (10, 13, 92, 110, 122) or action.getButtonCode() in (27, 61467, 61448):
            self.cancelled = True
            self.close()'''

py = re.sub(r'class ScraperProgressDialog\(xbmcgui\.WindowDialog\):.*?def search_external_cocoscrapers', betterpov_dialog + '\n\ndef search_external_cocoscrapers', py, flags=re.DOTALL)

# ส่งค่า fanart_url เข้าไปใน ScraperProgressDialog ด้วย
py = py.replace(
    "poster_art = li.getArt('poster') or li.getArt('icon') or ''\n        sDlg = ScraperProgressDialog(m_title, poster_art)",
    "poster_art = li.getArt('poster') or li.getArt('icon') or ''\n        fanart_art = li.getArt('fanart') or ''\n        sDlg = ScraperProgressDialog(m_title, poster_art, fanart_art)"
)

with open(py_path, 'w', encoding='utf-8') as f:
    f.write(py)

# แพ็กไฟล์ plugin.video.ryustream-1.0.0.zip ใหม่ทันที
zip_path = 'plugin.video.ryustream/plugin.video.ryustream-1.0.0.zip'
if os.path.exists(zip_path):
    os.remove(zip_path)

with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
    for root, dirs, files in os.walk('plugin.video.ryustream'):
        for file in files:
            if not file.endswith('.zip'):
                zf.write(os.path.join(root, file), os.path.relpath(os.path.join(root, file), '.'))

print("SUCCESS: Upgraded Scraper Dialog to BetterPOV Full Fanart Background style (v1.0.0)!")
