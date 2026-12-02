import os
import re
import zipfile

py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

new_resolver = '''def resolve_debrid_magnet(magnet_uri):
    ad_key = ADDON.getSetting('ad_apikey').strip()
    rd_key = ADDON.getSetting('rd_apikey').strip()
    pm_key = ADDON.getSetting('pm_apikey').strip()
    tb_key = ADDON.getSetting('tb_apikey').strip()

    # 1. AllDebrid Resolver (URL เต็มครบถ้วน)
    if ad_key:
        try:
            u1 = "https://" + "api." + "alldebrid.com" + "/v4/magnet/upload"
            r1 = SESSION.get(u1, params={'agent': 'RyuStream', 'apikey': ad_key, 'magnets[]': magnet_uri}, timeout=12).json()
            mags = r1.get('data', {}).get('magnets', list())
            if mags:
                mag_id = mags[0].get('id')
                u2 = "https://" + "api." + "alldebrid.com" + "/v4/magnet/status"
                r2 = SESSION.get(u2, params={'agent': 'RyuStream', 'apikey': ad_key, 'id': mag_id}, timeout=12).json()
                links = r2.get('data', {}).get('magnets', {}).get('links', list())
                if links:
                    best_link = max(links, key=lambda x: x.get('size', 0)).get('link')
                    u3 = "https://" + "api." + "alldebrid.com" + "/v4/link/unlock"
                    r3 = SESSION.get(u3, params={'agent': 'RyuStream', 'apikey': ad_key, 'link': best_link}, timeout=12).json()
                    stream_url = r3.get('data', {}).get('link')
                    if stream_url:
                        return stream_url
        except Exception as e:
            xbmcgui.Dialog().notification('AllDebrid Error', str(e)[:60], xbmcgui.NOTIFICATION_ERROR, 4000)

    # 2. Real-Debrid Resolver (แก้ไข Path เต็ม + เลือกไฟล์วิดีโอใหญ่สุดอัตโนมัติ)
    if rd_key:
        try:
            headers = {'Authorization': f'Bearer {rd_key}'}
            rd_base = "https://" + "api." + "real-debrid.com" + "/rest/1.0"
            r1 = SESSION.post(f"{rd_base}/torrents/addMagnet", data={'magnet': magnet_uri}, headers=headers, timeout=12).json()
            tid = r1.get('id')
            if not tid:
                err_msg = r1.get('error', 'Invalid Token or Magnet')
                xbmcgui.Dialog().notification('Real-Debrid', str(err_msg), xbmcgui.NOTIFICATION_ERROR, 5000)
                return None

            # ดึงรายชื่อไฟล์ในทอร์เรนต์เพื่อเลือกเฉพาะไฟล์วิดีโอขนาดใหญ่สุด (ป้องกันไฟล์ซับ/ตัวอย่างติดมา)
            info = SESSION.get(f"{rd_base}/torrents/info/{tid}", headers=headers, timeout=12).json()
            files = info.get('files', list())
            vid_files = [f for f in files if f.get('path', '').lower().endswith(('.mkv', '.mp4', '.avi', '.mov', '.ts'))]
            if vid_files:
                best_file = max(vid_files, key=lambda x: x.get('bytes', 0))
                file_ids = str(best_file['id'])
            else:
                file_ids = 'all'

            SESSION.post(f"{rd_base}/torrents/selectFiles/{tid}", data={'files': file_ids}, headers=headers, timeout=12)

            # รอตรวจสอบสถานะลิงก์พร้อมเล่น (สูงสุด 5 วินาทีสำหรับไฟล์ Cached)
            for _ in range(5):
                xbmc.sleep(1000)
                info = SESSION.get(f"{rd_base}/torrents/info/{tid}", headers=headers, timeout=12).json()
                links = info.get('links', list())
                if links:
                    unres = SESSION.post(f"{rd_base}/unrestrict/link", data={'link': links[0]}, headers=headers, timeout=12).json()
                    if unres.get('download'):
                        return unres['download']
                if info.get('status') in ('downloading', 'queued', 'magnet_conversion'):
                    xbmcgui.Dialog().notification('Real-Debrid', 'Not cached yet (Downloading to RD cloud)', xbmcgui.NOTIFICATION_WARNING, 5000)
                    return None
        except Exception as e:
            xbmcgui.Dialog().notification('Real-Debrid Error', str(e)[:60], xbmcgui.NOTIFICATION_ERROR, 5000)

    # 3. Premiumize Resolver
    if pm_key:
        try:
            r1 = SESSION.post("https://" + "www.premiumize.me/api/transfer/directdl", data={'apikey': pm_key, 'src': magnet_uri}, timeout=15).json()
            content = r1.get('content', list())
            if content:
                best = max(content, key=lambda x: x.get('size', 0))
                if best.get('link'):
                    return best['link']
        except Exception:
            pass

    # 4. TorBox Resolver
    if tb_key:
        try:
            headers = {'Authorization': f'Bearer {tb_key}'}
            r1 = SESSION.post("https://" + "api.torbox.app/v1/api/torrents/createtorrent", data={'magnet': magnet_uri}, headers=headers, timeout=12).json()
            tid = r1.get('data', {}).get('torrent_id')
            if tid:
                xbmc.sleep(1000)
                r2 = SESSION.get("https://" + "api.torbox.app/v1/api/torrents/requestdl", params={'token': tb_key, 'torrent_id': tid, 'file_id': 0, 'zip_link': 'false'}, timeout=12).json()
                if r2.get('data'):
                    return r2['data']
        except Exception:
            pass

    return None'''

py = re.sub(r'def resolve_debrid_magnet\(magnet_uri\):.*?def search_internal_streams', new_resolver + '\n\ndef search_internal_streams', py, flags=re.DOTALL)

# แก้ไขบรรทัดเรียกใช้ index ในจุดอื่นให้สมบูรณ์ 100%
py = py.replace("short_label = self.quality_mode.split(' ')", "short_label = self.quality_mode.split(' ')[0]")
py = py.replace('self.quality_mode.split(" ")', 'self.quality_mode.split(" ")[0]')

with open(py_path, 'w', encoding='utf-8') as f:
    f.write(py)

# ขยับเวอร์ชันเป็น 3.0.6 ในทุกไฟล์
for path in ['plugin.video.ryustream/addon.xml', 'addons.xml', 'index.html', 'plugin.video.ryustream/resources/skins/Default/1080i/ryu_home.xml']:
    if os.path.exists(path):
        with open(path, 'r', encoding='utf-8') as f:
            c = f.read()
        c = re.sub(r'3\.0\.\d+', '3.0.6', c)
        c = c.replace('addon="xbmc.python" version="3.0.6"', 'addon="xbmc.python" version="3.0.0"')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(c)

# แพ็กไฟล์ plugin.video.ryustream-3.0.6.zip ทันที
zip_path = 'plugin.video.ryustream/plugin.video.ryustream-3.0.6.zip'
with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
    for root, dirs, files in os.walk('plugin.video.ryustream'):
        for file in files:
            if file.endswith('.zip'):
                continue
            full_path = os.path.join(root, file)
            rel_path = os.path.relpath(full_path, '.')
            zf.write(full_path, rel_path)

print("SUCCESS: Fixed Real-Debrid & AllDebrid stream resolver and packaged v3.0.6!")
