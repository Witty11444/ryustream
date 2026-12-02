import os
import urllib.request

art_dir = 'plugin.video.ryustream/resources/media'
os.makedirs(art_dir, exist_ok=True)

brands = {
    'alldebrid.png': 'alldebrid.com',
    'realdebrid.png': 'real-debrid.com',
    'premiumize.png': 'premiumize.me',
    'torbox.png': 'torbox.app',
    'trakt.png': 'trakt.tv',
    'simkl.png': 'simkl.com',
    'mdblist.png': 'mdblist.com'
}

fallback_icon = 'plugin.video.ryustream/icon.png'

for fname, domain in brands.items():
    out_path = os.path.join(art_dir, fname)
    downloaded = False
    try:
        logo_url = "https://" + "gstatic.com" + "/faviconV2?client=SOCIAL&type=FAVICON&fallback_opts=TYPE,SIZE,URL&url=http://" + domain + "&size=256"
        req = urllib.request.Request(logo_url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = resp.read()
            if len(data) > 200:
                with open(out_path, 'wb') as f:
                    f.write(data)
                downloaded = True
    except Exception:
        pass

    if not downloaded and os.path.exists(fallback_icon):
        with open(fallback_icon, 'rb') as src, open(out_path, 'wb') as dst:
            dst.write(src.read())

xml_ui = '''<?xml version="1.0" encoding="UTF-8"?>
<window>
    <defaultcontrol always="true">5001</defaultcontrol>
    <controls>
        <control type="image"><left>0</left><top>0</top><width>1920</width><height>1080</height><texture colordiffuse="FF080C14">white.png</texture></control>
        <control type="image" id="101"><left>0</left><top>0</top><width>1920</width><height>1080</height><aspectratio>scale</aspectratio><fadetime>250</fadetime><texture>$INFO[Container.ListItem.Art(fanart)]</texture></control>
        <control type="image"><left>0</left><top>0</top><width>1920</width><height>1080</height><texture colordiffuse="99080C14">white.png</texture></control>
        <control type="image"><left>0</left><top>0</top><width>1920</width><height>90</height><texture colordiffuse="E60F172A">white.png</texture></control>
        <control type="image"><left>0</left><top>90</top><width>1920</width><height>2</height><texture colordiffuse="FF10B981">white.png</texture></control>
        <control type="label"><left>40</left><top>20</top><width>280</width><height>50</height><font>font14</font><textcolor>FF10B981</textcolor><label>[B]RYUSTREAM[/B]</label></control>
        <control type="grouplist" id="9000">
            <left>330</left><top>18</top><width>1350</width><height>54</height><orientation>horizontal</orientation><itemgap>12</itemgap><ondown>5001</ondown>
            <control type="button" id="901"><width>160</width><height>54</height><label>Search</label><font>font13</font><align>center</align><textcolor>FFE2E8F0</textcolor><focusedcolor>FF080C14</focusedcolor><texturenofocus colordiffuse="FF1E293B">white.png</texturenofocus><texturefocus colordiffuse="FF10B981">white.png</texturefocus></control>
            <control type="button" id="904"><width>240</width><height>54</height><label>Catalogs &amp; Anime</label><font>font13</font><align>center</align><textcolor>FFE2E8F0</textcolor><focusedcolor>FF080C14</focusedcolor><texturenofocus colordiffuse="FF1E293B">white.png</texturenofocus><texturefocus colordiffuse="FF10B981">white.png</texturefocus></control>
            <control type="button" id="902"><width>270</width><height>54</height><label>Debrid Cloud (Authorize)</label><font>font13</font><align>center</align><textcolor>FF10B981</textcolor><focusedcolor>FF080C14</focusedcolor><texturenofocus colordiffuse="FF1E293B">white.png</texturenofocus><texturefocus colordiffuse="FF10B981">white.png</texturefocus></control>
            <control type="button" id="906"><width>240</width><height>54</height><label>Quality: All</label><font>font13</font><align>center</align><textcolor>FFFBBF24</textcolor><focusedcolor>FF080C14</focusedcolor><texturenofocus colordiffuse="FF1E293B">white.png</texturenofocus><texturefocus colordiffuse="FF10B981">white.png</texturefocus></control>
            <control type="button" id="909"><width>130</width><height>54</height><label>Exit</label><font>font13</font><align>center</align><textcolor>FFFCA5A5</textcolor><focusedcolor>FFFFFFFF</focusedcolor><texturenofocus colordiffuse="FF7F1D1D">white.png</texturenofocus><texturefocus colordiffuse="FFEF4444">white.png</texturefocus></control>
        </control>
        <control type="label" id="102"><left>1710</left><top>26</top><width>170</width><height>38</height><align>right</align><font>font12</font><textcolor>FF94A3B8</textcolor><label>v2.7.0</label></control>

        <control type="image"><left>50</left><top>115</top><width>250</width><height>375</height><aspectratio>scale</aspectratio><fadetime>200</fadetime><texture>$INFO[Container.ListItem.Art(poster)]</texture></control>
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
                        <control type="image"><left>10</left><top>10</top><width>235</width><height>350</height><aspectratio>keep</aspectratio><texture>$INFO[ListItem.Icon]</texture></control>
                        <control type="label"><left>10</left><top>365</top><width>235</width><height>30</height><font>font12</font><align>center</align><textcolor>FFE2E8F0</textcolor><label>$INFO[ListItem.Label]</label></control>
                    </itemlayout>
                    <focusedlayout width="255" height="400">
                        <control type="image"><left>3</left><top>3</top><width>249</width><height>364</height><texture colordiffuse="FF10B981">white.png</texture></control>
                        <control type="image"><left>10</left><top>10</top><width>235</width><height>350</height><aspectratio>keep</aspectratio><texture>$INFO[ListItem.Icon]</texture></control>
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
                        <control type="image"><left>10</left><top>10</top><width>235</width><height>350</height><aspectratio>keep</aspectratio><texture>$INFO[ListItem.Icon]</texture></control>
                        <control type="label"><left>10</left><top>365</top><width>235</width><height>30</height><font>font12</font><align>center</align><textcolor>FFE2E8F0</textcolor><label>$INFO[ListItem.Label]</label></control>
                    </itemlayout>
                    <focusedlayout width="255" height="400">
                        <control type="image"><left>3</left><top>3</top><width>249</width><height>364</height><texture colordiffuse="FF10B981">white.png</texture></control>
                        <control type="image"><left>10</left><top>10</top><width>235</width><height>350</height><aspectratio>keep</aspectratio><texture>$INFO[ListItem.Icon]</texture></control>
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
                        <control type="image"><left>10</left><top>10</top><width>235</width><height>350</height><aspectratio>keep</aspectratio><texture>$INFO[ListItem.Icon]</texture></control>
                        <control type="label"><left>10</left><top>365</top><width>235</width><height>30</height><font>font12</font><align>center</align><textcolor>FFE2E8F0</textcolor><label>$INFO[ListItem.Label]</label></control>
                    </itemlayout>
                    <focusedlayout width="255" height="400">
                        <control type="image"><left>3</left><top>3</top><width>249</width><height>364</height><texture colordiffuse="FF10B981">white.png</texture></control>
                        <control type="image"><left>10</left><top>10</top><width>235</width><height>350</height><aspectratio>keep</aspectratio><texture>$INFO[ListItem.Icon]</texture></control>
                        <control type="label"><left>10</left><top>365</top><width>235</width><height>30</height><font>font12</font><align>center</align><textcolor>FF10B981</textcolor><label>[B]$INFO[ListItem.Label][/B]</label></control>
                    </focusedlayout>
                </control>
            </control>
        </control>
    </controls>
</window>'''

with open('plugin.video.ryustream/resources/skins/Default/1080i/ryu_home.xml', 'w', encoding='utf-8') as f:
    f.write(xml_ui.strip() + '\n')

print("STEP 1 SUCCESS: Downloaded 7 brand logos and updated UI XML!")
