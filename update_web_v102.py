html_part1 = '''<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>RyuStream v1.0.2 - Lightweight Kodi Debrid &amp; Media Hub</title>
  <style>
    body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #0b111e; color: #e2e8f0; line-height: 1.6; }
    .container { max-width: 820px; margin: 0 auto; padding: 40px 20px; }
    .badge { display: inline-block; background: rgba(16,185,129,0.15); color: #10b981; border: 1px solid #10b981; padding: 4px 12px; border-radius: 999px; font-size: 13px; font-weight: 700; }
    h1 { font-size: 42px; margin: 12px 0 8px; color: #ffffff; letter-spacing: 1px; }
    .sub { color: #94a3b8; font-size: 16px; margin-bottom: 28px; }
    .btns { display: flex; flex-wrap: wrap; gap: 12px; margin-bottom: 36px; }
    .btn { text-decoration: none; padding: 12px 22px; border-radius: 10px; font-weight: 700; font-size: 15px; }
    .btn-primary { background: #10b981; color: #080c14; }
    .btn-secondary { background: #1e293b; color: #ffffff; border: 1px solid #334155; }
    .btn-coffee { background: #fbbf24; color: #080c14; }
    .card { background: #111827; border: 1px solid #1f2937; border-radius: 14px; padding: 24px; margin-bottom: 24px; }
    h2 { margin-top: 0; color: #10b981; font-size: 20px; }
    code { background: #1e293b; color: #38bdf8; padding: 3px 8px; border-radius: 6px; font-size: 14px; }
    ol { padding-left: 20px; }
    li { margin-bottom: 10px; }
    .files a { display: block; color: #38bdf8; text-decoration: none; padding: 6px 0; font-family: monospace; font-size: 15px; }
    .files a:hover { text-decoration: underline; }
    .footer { color: #64748b; font-size: 13px; margin-top: 32px; border-top: 1px solid #1f2937; padding-top: 16px; }
  </style>
</head>
'''
html_part2 = '''<body>
  <div class="container">
    <span class="badge">NEW RELEASE: v1.0.2 OFFICIAL</span>
    <h1>RYUSTREAM</h1>
    <p class="sub">AllDebrid &bull; Real-Debrid &bull; Premiumize &bull; TorBox &bull; Trakt &bull; Simkl &bull; MDBList<br>Ultra-Lightweight Kodi 20/21 Debrid &amp; Media Hub</p>

    <div class="btns">
      <a class="btn btn-primary" href="repository.ryustream-1.0.0.zip">Download Repository (Recommended)</a>
      <a class="btn btn-secondary" href="plugin.video.ryustream/plugin.video.ryustream-1.0.2.zip">Direct Add-on (v1.0.2)</a>
      <a class="btn btn-coffee" href="https://buymeacoffee.com" target="_blank">Buy Me a Coffee</a>
    </div>

    <div class="card">
      <h2>How to Install in Kodi (2 Minutes)</h2>
      <ol>
        <li>Open Kodi, go to <b>Settings &rsaquo; System &rsaquo; Add-ons</b> and enable <b>Unknown sources</b>.</li>
        <li>Go back to <b>Settings &rsaquo; File manager &rsaquo; Add source</b>.</li>
        <li>Click <code>&lt;None&gt;</code>, type: <code>https://github.io</code> and name it <b>ryustream</b>.</li>
        <li>Go to <b>Add-ons &rsaquo; Install from zip file &rsaquo; ryustream</b> and select <code>repository.ryustream-1.0.0.zip</code>.</li>
        <li>Go to <b>Install from repository &rsaquo; RyuStream Repository &rsaquo; Video add-ons</b> and install <b>RyuStream</b>.</li>
        <li>Open <b>RyuStream</b>, click <b>Debrid Cloud (Authorize)</b> and scan the QR Code with your phone.</li>
      </ol>
    </div>

    <div class="card">
      <h2>Support &amp; Contact</h2>
      <p><b>Thailand Users:</b> Contact Admin via <b>LINE ID: @631llmic</b></p>
      <p><b>Global Users:</b> Enjoying RyuStream? <a href="https://buymeacoffee.com" target="_blank" style="color:#fbbf24;font-weight:bold;">Support on Buy Me a Coffee</a></p>
    </div>

    <div class="card files">
      <h2>Direct File Index (Kodi File Manager)</h2>
      <a href="repository.ryustream-1.0.0.zip">repository.ryustream-1.0.0.zip</a>
      <a href="plugin.video.ryustream/plugin.video.ryustream-1.0.2.zip">plugin.video.ryustream-1.0.2.zip</a>
    </div>

    <div class="footer">
      <b>Legal Disclaimer:</b> RyuStream is a free, open-source (GPL-3.0) cloud management front-end for Kodi. It does not host, store, or distribute any media content. Metadata provided by TMDb.
    </div>
  </div>
</body>
</html>'''

with open('index.html', 'w', encoding='utf-8') as f:
    f.write(html_part1.strip() + '\n' + html_part2.strip() + '\n')

print("SUCCESS: Updated index.html to v1.0.2!")
