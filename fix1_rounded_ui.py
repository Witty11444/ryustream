import os
import zlib
import struct

media_dir = 'plugin.video.ryustream/resources/skins/Default/media'
os.makedirs(media_dir, exist_ok=True)

def create_rounded_png(filename, w=240, h=360, r=22):
    raw_data = bytearray()
    for y in range(h):
        raw_data.append(0)
        for x in range(w):
            dx = max(r - x, 0, x - (w - 1 - r))
            dy = max(r - y, 0, y - (h - 1 - r))
            dist = (dx * dx + dy * dy) ** 0.5
            if dist <= r - 0.8:
                alpha = 255
            elif dist <= r + 0.5:
                alpha = int(255 * (r + 0.5 - dist) / 1.3)
            else:
                alpha = 0
            raw_data.extend((255, 255, 255, max(0, min(255, alpha))))

    def make_chunk(chunk_type, data):
        chunk = chunk_type + data
        return struct.pack('!I', len(data)) + chunk + struct.pack('!I', zlib.crc32(chunk) & 0xffffffff)

    ihdr = struct.pack('!IIBBBBB', w, h, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(raw_data), 9)
    png_bytes = b'\x89PNG\r\n\x1a\n' + make_chunk(b'IHDR', ihdr) + make_chunk(b'IDAT', idat) + make_chunk(b'IEND', b'')
    with open(filename, 'wb') as f:
        f.write(png_bytes)

def create_corner_mask(filename, w=235, h=350, r=20):
    raw_data = bytearray()
    for y in range(h):
        raw_data.append(0)
        for x in range(w):
            dx = max(r - x, 0, x - (w - 1 - r))
            dy = max(r - y, 0, y - (h - 1 - r))
            dist = (dx * dx + dy * dy) ** 0.5
            if dist <= r - 0.8:
                alpha = 0
            elif dist <= r + 0.5:
                alpha = int(255 * (dist - (r - 0.8)) / 1.3)
            else:
                alpha = 255
            raw_data.extend((11, 17, 30, max(0, min(255, alpha))))

    def make_chunk(chunk_type, data):
        chunk = chunk_type + data
        return struct.pack('!I', len(data)) + chunk + struct.pack('!I', zlib.crc32(chunk) & 0xffffffff)

    ihdr = struct.pack('!IIBBBBB', w, h, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(raw_data), 9)
    png_bytes = b'\x89PNG\r\n\x1a\n' + make_chunk(b'IHDR', ihdr) + make_chunk(b'IDAT', idat) + make_chunk(b'IEND', b'')
    with open(filename, 'wb') as f:
        f.write(png_bytes)

create_rounded_png(os.path.join(media_dir, 'pill.png'))
create_corner_mask(os.path.join(media_dir, 'poster_mask.png'))

src_icon = 'plugin.video.ryustream/icon.png'
dst_icon = os.path.join(media_dir, 'ryu_logo.png')
if os.path.exists(src_icon):
    with open(src_icon, 'rb') as f1, open(dst_icon, 'wb') as f2:
        f2.write(f1.read())

xml_ui = '''<?xml version="1.0" encoding="UTF-8"?>
<window>
    <defaultcontrol always="true">5001</defaultcontrol>
    <controls>
        <control type="image"><left>0</left><top>0</top><width>1920</width><height>1080</height><texture colordiffuse="FF0B111E">white.png</texture></control>
        <control type="image" id="101"><left>0</left><top>0</top><width>1920</width><height>1080</height><aspectratio>scale</aspectratio><fadetime>250</fadetime><texture>$INFO[Container.ListItem.Art(fanart)]</texture></control>
        <control type="image"><left>0</left><top>0</top><width>1920</width><height>1080</height><texture colordiffuse="A80B111E">white.png</texture></control>

        <control type="image"><left>0</left><top>0</top><width>1920</width><height>88</height><texture colordiffuse="CC0B111E">white.png</texture></control>
        <control type="image"><left>0</left><top>88</top><width>1920</width><height>1</height><texture colordiffuse="3310B981">white.png</texture></control>

        <control type="image"><left>40</left><top>16</top><width>56</width><height>56</height><aspectratio>keep</aspectratio><texture>ryu_logo.png</texture></control>
        <control type="label"><left>108</left><top>20</top><width>240</width><height>48</height><font>font14</font><textcolor>FF10B981</textcolor><label>[B]RYUSTREAM[/B]</label></control>

        <control type="grouplist" id="9000">
            <left>350</left><top>18</top><width>1350</width><height>54</height><orientation>horizontal</orientation><itemgap>20</itemgap><ondown>5001</ondown>
            <control type="button" id="901"><width>130</width><height>54</height><label>Search</label><font>font13</font><align>center</align><textcolor>FFCBD5E1</textcolor><focusedcolor>FF10B981</focusedcolor><texturenofocus></texturenofocus><texturefocus border="2" colordiffuse="FF10B981">white.png</texturefocus></control>
            <control type="button" id="904"><width>230</width><height>54</height><label>Catalogs &amp; Anime</label><font>font13</font><align>center</align><textcolor>FFCBD5E1</textcolor><focusedcolor>FF10B981</focusedcolor><texturenofocus></texturenofocus><texturefocus border="2" colordiffuse="FF10B981">white.png</texturefocus></control>
            <control type="button" id="902"><width>270</width><height>54</height><label>Debrid Cloud (Authorize)</label><font>font13</font><align>center</align><textcolor>FFCBD5E1</textcolor><focusedcolor>FF10B981</focusedcolor><texturenofocus></texturenofocus><texturefocus border="2" colordiffuse="FF10B981">white.png</texturefocus></control>
            <control type="button" id="906"><width>210</width><height>54</height><label>Quality: All</label><font>font13</font><align>center</align><textcolor>FFFBBF24</textcolor><focusedcolor>FF10B981</focusedcolor><texturenofocus></texturenofocus><texturefocus border="2" colordiffuse="FF10B981">white.png</texturefocus></control>
            <control type="button" id="909"><width>100</width><height>54</height><label>Exit</label><font>font13</font><align>center</align><textcolor>FFF87171</textcolor><focusedcolor>FFEF4444</focusedcolor><texturenofocus></texturenofocus><texturefocus border="2" colordiffuse="FFEF4444">white.png</texturefocus></control>
        </control>
        <control type="label" id="102"><left>1720</left><top>26</top><width>160</width><height>38</height><align>right</align><font>font12</font><textcolor>FF64748B</textcolor><label>v2.7.5</label></control>

        <control type="group">
            <left>50</left><top>115</top><width>250</width><height>375</height>
            <control type="image"><left>0</left><top>0</top><width>250</width><height>375</height><aspectratio>scale</aspectratio><fadetime>200</fadetime><texture>$INFO[Container.ListItem.Art(poster)]</texture></control>
            <control type="image"><left>0</left><top>0</top><width>250</width><height>375</height><texture>poster_mask.png</texture></control>
        </control>
        <control type="label"><left>340</left><top>125</top><width>1520</width><height>60</height><font>font14</font><textcolor>FFFFFFFF</textcolor><label>[B]$INFO[Container.ListItem.Label][/B]</label></control>
        <control type="label"><left>340</left><top>195</top><width>900</width><height>40</height><font>font13</font><textcolor>FF10B981</textcolor><label>[B]$INFO[Container.ListItem.Property(subtitle)][/B]</label></control>
        <control type="textbox"><left>340</left><top>245</top><width>1500</width><height>235</height><font>font13</font><textcolor>FFCBD5E1</textcolor><label>$INFO[Container.ListItem.Plot]</label></control>

        <control type="grouplist" id="8000">
            <left>30</left><top>520</top><width>1860</width><height>560</height>
            <orientation>vertical</orientation>
            <itemgap>15</itemgap>
            <scrolltime>250</scrolltime>
            <onup>9000</onup>

            <control type="group">
                <width>1860</width><height>460</height>
                <control type="label" id="103"><left>10</left><top>0</top><width>1200</width><height>40</height><font>font14</font><textcolor>FF10B981</textcolor><label>[B]TRENDING NOW[/B]</label></control>
                <control type="panel" id="5001">
                    <left>0</left><top>45</top><width>1860</width><height>410</height><orientation>horizontal</orientation><onup>9000</onup><ondown>5002</ondown>
                    <itemlayout width="255" height="400">
                        <control type="image"><left>10</left><top>10</top><width>235</width><height>350</height><aspectratio>scale</aspectratio><texture>$INFO[ListItem.Icon]</texture></control>
                        <control type="image"><left>10</left><top>10</top><width>235</width><height>350</height><texture>poster_mask.png</texture></control>
                        <control type="label"><left>10</left><top>365</top><width>235</width><height>30</height><font>font12</font><align>center</align><textcolor>FFE2E8F0</textcolor><label>$INFO[ListItem.Label]</label></control>
                    </itemlayout>
                    <focusedlayout width="255" height="400">
                        <control type="image"><left>3</left><top>3</top><width>249</width><height>364</height><texture border="22" colordiffuse="FF10B981">pill.png</texture></control>
                        <control type="image"><left>10</left><top>10</top><width>235</width><height>350</height><aspectratio>scale</aspectratio><texture>$INFO[ListItem.Icon]</texture></control>
                        <control type="image"><left>10</left><top>10</top><width>235</width><height>350</height><texture>poster_mask.png</texture></control>
                        <control type="label"><left>10</left><top>365</top><width>235</width><height>30</height><font>font12</font><align>center</align><textcolor>FF10B981</textcolor><label>[B]$INFO[ListItem.Label][/B]</label></control>
                    </focusedlayout>
                </control>
            </control>

            <control type="group">
                <width>1860</width><height>460</height>
                <control type="label" id="104"><left>10</left><top>0</top><width>1200</width><height>40</height><font>font14</font><textcolor>FF10B981</textcolor><label>[B]POPULAR MOVIES[/B]</label></control>
                <control type="panel" id="5002">
                    <left>0</left><top>45</top><width>1860</width><height>410</height><orientation>horizontal</orientation><onup>5001</onup><ondown>5003</ondown>
                    <itemlayout width="255" height="400">
                        <control type="image"><left>10</left><top>10</top><width>235</width><height>350</height><aspectratio>scale</aspectratio><texture>$INFO[ListItem.Icon]</texture></control>
                        <control type="image"><left>10</left><top>10</top><width>235</width><height>350</height><texture>poster_mask.png</texture></control>
                        <control type="label"><left>10</left><top>365</top><width>235</width><height>30</height><font>font12</font><align>center</align><textcolor>FFE2E8F0</textcolor><label>$INFO[ListItem.Label]</label></control>
                    </itemlayout>
                    <focusedlayout width="255" height="400">
                        <control type="image"><left>3</left><top>3</top><width>249</width><height>364</height><texture border="22" colordiffuse="FF10B981">pill.png</texture></control>
                        <control type="image"><left>10</left><top>10</top><width>235</width><height>350</height><aspectratio>scale</aspectratio><texture>$INFO[ListItem.Icon]</texture></control>
                        <control type="image"><left>10</left><top>10</top><width>235</width><height>350</height><texture>poster_mask.png</texture></control>
                        <control type="label"><left>10</left><top>365</top><width>235</width><height>30</height><font>font12</font><align>center</align><textcolor>FF10B981</textcolor><label>[B]$INFO[ListItem.Label][/B]</label></control>
                    </focusedlayout>
                </control>
            </control>

            <control type="group">
                <width>1860</width><height>460</height>
                <control type="label" id="105"><left>10</left><top>0</top><width>1200</width><height>40</height><font>font14</font><textcolor>FF10B981</textcolor><label>[B]POPULAR ANIME &amp; SERIES[/B]</label></control>
                <control type="panel" id="5003">
                    <left>0</left><top>45</top><width>1860</width><height>410</height><orientation>horizontal</orientation><onup>5002</onup>
                    <itemlayout width="255" height="400">
                        <control type="image"><left>10</left><top>10</top><width>235</width><height>350</height><aspectratio>scale</aspectratio><texture>$INFO[ListItem.Icon]</texture></control>
                        <control type="image"><left>10</left><top>10</top><width>235</width><height>350</height><texture>poster_mask.png</texture></control>
                        <control type="label"><left>10</left><top>365</top><width>235</width><height>30</height><font>font12</font><align>center</align><textcolor>FFE2E8F0</textcolor><label>$INFO[ListItem.Label]</label></control>
                    </itemlayout>
                    <focusedlayout width="255" height="400">
                        <control type="image"><left>3</left><top>3</top><width>249</width><height>364</height><texture border="22" colordiffuse="FF10B981">pill.png</texture></control>
                        <control type="image"><left>10</left><top>10</top><width>235</width><height>350</height><aspectratio>scale</aspectratio><texture>$INFO[ListItem.Icon]</texture></control>
                        <control type="image"><left>10</left><top>10</top><width>235</width><height>350</height><texture>poster_mask.png</texture></control>
                        <control type="label"><left>10</left><top>365</top><width>235</width><height>30</height><font>font12</font><align>center</align><textcolor>FF10B981</textcolor><label>[B]$INFO[ListItem.Label][/B]</label></control>
                    </focusedlayout>
                </control>
            </control>
        </control>
    </controls>
</window>'''

with open('plugin.video.ryustream/resources/skins/Default/1080i/ryu_home.xml', 'w', encoding='utf-8') as f:
    f.write(xml_ui.strip() + '\n')

print("FIX 1 SUCCESS: Updated UI with RyuStream logo, frameless top menu, and rounded-corner posters!")
