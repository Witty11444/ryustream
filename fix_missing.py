import os

def write_file(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(content.strip() + '\n')
    print("Created:", path)

# 1. สร้าง plugin.video.ryustream/addon.xml
write_file('plugin.video.ryustream/addon.xml', '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<addon id="plugin.video.ryustream" name="RyuStream" version="2.1.0" provider-name="RyuStream Official">
    <requires>
        <import addon="xbmc.python" version="3.0.1"/>
        <import addon="script.module.requests" version="2.25.1"/>
    </requires>
    <extension point="xbmc.python.pluginsource" library="default.py">
        <provides>video</provides>
    </extension>
    <extension point="xbmc.addon.metadata">
        <summary lang="en">RyuStream - All-In-One Debrid, Trakt, Simkl &amp; MDBList Hub</summary>
        <summary lang="th">RyuStream - ศูนย์รวม AllDebrid, TorBox, Real-Debrid, Trakt, Simkl และ MDBList ความเร็วสูง</summary>
        <description lang="en">Ultra-fast Kodi media hub supporting AllDebrid, TorBox, Real-Debrid, Trakt, Simkl, and MDBList with custom TV UI.</description>
        <description lang="th">เครื่องมือจัดการคลาวด์และรายการโปรดครบวงจร รองรับ AllDebrid, TorBox, Real-Debrid, Trakt, Simkl และ MDBList ปรับจูนความเร็วเพื่อ Android TV</description>
        <platform>all</platform>
        <license>GPL-3.0-only</license>
        <assets>
            <icon>icon.png</icon>
            <fanart>fanart.jpg</fanart>
        </assets>
    </extension>
</addon>''')

# 2. สร้าง plugin.video.ryustream/resources/settings.xml
write_file('plugin.video.ryustream/resources/settings.xml', '''<?xml version="1.0" encoding="utf-8" standalone="yes"?>
<settings>
    <category label="1. Debrid Accounts / บัญชีคลาวด์">
        <setting label="[COLOR cyan]AllDebrid (Recommended / แนะนำ)[/COLOR]" type="lsep"/>
        <setting id="enable_ad" type="bool" label="เปิดใช้งาน AllDebrid Cloud" default="true"/>
        <setting id="ad_apikey" type="text" label="AllDebrid API Key" default="" enable="false"/>
        <setting id="ad_username" type="text" label="AllDebrid User" default="-" enable="false"/>
        <setting type="action" label=">> Authorize AllDebrid (PIN 4 หลัก) <<" action="RunPlugin(plugin://plugin.video.ryustream/?action=auth_alldebrid)"/>
        <setting type="sep"/>

        <setting label="[COLOR gold]TorBox &amp; Real-Debrid (Optional)[/COLOR]" type="lsep"/>
        <setting id="enable_tb" type="bool" label="เปิดใช้งาน TorBox Cloud" default="true"/>
        <setting id="tb_apikey" type="text" label="TorBox API Key" default="" enable="eq(-1,true)"/>
        <setting id="enable_rd" type="bool" label="เปิดใช้งาน Real-Debrid Cloud" default="true"/>
        <setting id="rd_apikey" type="text" label="Real-Debrid API Token" default="" enable="eq(-1,true)"/>
        <setting type="sep"/>

        <setting label="TH Support: LINE ID @631llmic | Global: ://buymeacoffee.com" type="lsep"/>
    </category>

    <category label="2. Trakt / Simkl / MDBList">
        <setting label="[COLOR lime]Trakt.tv[/COLOR]" type="lsep"/>
        <setting id="trakt_token" type="text" label="Trakt Access Token" default="" enable="false"/>
        <setting type="action" label=">> Authorize Trakt (PIN) <<" action="RunPlugin(plugin://plugin.video.ryustream/?action=auth_trakt)"/>
        <setting type="sep"/>

        <setting label="[COLOR cyan]Simkl.com[/COLOR]" type="lsep"/>
        <setting id="simkl_token" type="text" label="Simkl Access Token" default="" enable="false"/>
        <setting type="action" label=">> Authorize Simkl (PIN) <<" action="RunPlugin(plugin://plugin.video.ryustream/?action=auth_simkl)"/>
        <setting type="sep"/>

        <setting label="[COLOR gold]MDBList.com[/COLOR]" type="lsep"/>
        <setting id="mdblist_apikey" type="text" label="MDBList API Key" default=""/>
    </category>

    <category label="3. Metadata (TMDb)">
        <setting id="tmdb_apikey" type="text" label="TMDb API Key (v3)" default=""/>
    </category>

    <category label="4. Subtitles (SubMaker)">
        <setting label="[COLOR cyan]SubMaker ElfHosted (ซับไทย / AI Translate)[/COLOR]" type="lsep"/>
        <setting id="submaker_url" type="text" label="SubMaker Manifest URL (วางลิงก์จาก ://elfhosted.com)" default=""/>
    </category>

    <category label="5. Maintenance / บำรุงรักษา">
        <setting label="[COLOR cyan]จัดการหน่วยความจำแคชแยกส่วน (แบบเดียวกับ POV)[/COLOR]" type="lsep"/>
        <setting type="action" label="1. Clear Metadata Cache (ล้างแคชปกหนัง &amp; เรื่องย่อ TMDb)" action="RunPlugin(plugin://plugin.video.ryustream/?action=clear_cache&amp;type=tmdb)"/>
        <setting type="action" label="2. Clear Lists Cache (ล้างแคชรายการ Trakt / Simkl / MDBList)" action="RunPlugin(plugin://plugin.video.ryustream/?action=clear_cache&amp;type=lists)"/>
        <setting type="action" label="3. Clear All Cache &amp; Optimize (ล้างแคชทั้งหมด + คืนพื้นที่)" action="RunPlugin(plugin://plugin.video.ryustream/?action=clear_cache&amp;type=all)"/>
    </category>
</settings>''')
# 3. สร้าง plugin.video.ryustream/resources/skins/Default/1080i/ryu_home.xml
write_file('plugin.video.ryustream/resources/skins/Default/1080i/ryu_home.xml', '''<?xml version="1.0" encoding="UTF-8"?>
<window>
    <defaultcontrol always="true">5000</defaultcontrol>
    <controls>
        <control type="image"><left>0</left><top>0</top><width>1920</width><height>1080</height><texture colordiffuse="FF080C14">special://xbmc/media/blank.png</texture></control>
        <control type="image" id="101"><left>0</left><top>0</top><width>1920</width><height>1080</height><aspectratio>scale</aspectratio><fadetime>250</fadetime><texture>$INFO[Container(5000).ListItem.Art(fanart)]</texture></control>
        <control type="image"><left>0</left><top>0</top><width>1920</width><height>1080</height><texture colordiffuse="D9080C14">special://xbmc/media/blank.png</texture></control>
        <control type="image"><left>0</left><top>0</top><width>1920</width><height>95</height><texture colordiffuse="E60F172A">special://xbmc/media/blank.png</texture></control>
        <control type="image"><left>0</left><top>95</top><width>1920</width><height>2</height><texture colordiffuse="FF10B981">special://xbmc/media/blank.png</texture></control>
        <control type="label"><left>50</left><top>22</top><width>300</width><height>50</height><font>font36_title</font><textcolor>FF10B981</textcolor><label>[B]RYUSTREAM[/B]</label></control>
        <control type="grouplist" id="9000">
            <left>350</left><top>20</top><width>1050</width><height>55</height><orientation>horizontal</orientation><itemgap>12</itemgap><ondown>5000</ondown>
            <control type="button" id="901"><width>190</width><height>55</height><label>ค้นหา / Search</label><font>font13</font><align>center</align><textcolor>FFE2E8F0</textcolor><focusedcolor>FF080C14</focusedcolor><texturenofocus colordiffuse="FF1E293B">special://xbmc/media/blank.png</texturenofocus><texturefocus colordiffuse="FF10B981">special://xbmc/media/blank.png</texturefocus></control>
            <control type="button" id="904"><width>240</width><height>55</height><label>Trakt / Simkl / List</label><font>font13</font><align>center</align><textcolor>FFE2E8F0</textcolor><focusedcolor>FF080C14</focusedcolor><texturenofocus colordiffuse="FF1E293B">special://xbmc/media/blank.png</texturenofocus><texturefocus colordiffuse="FF10B981">special://xbmc/media/blank.png</texturefocus></control>
            <control type="button" id="902"><width>220</width><height>55</height><label>Debrid Cloud</label><font>font13</font><align>center</align><textcolor>FFE2E8F0</textcolor><focusedcolor>FF080C14</focusedcolor><texturenofocus colordiffuse="FF1E293B">special://xbmc/media/blank.png</texturenofocus><texturefocus colordiffuse="FF10B981">special://xbmc/media/blank.png</texturefocus></control>
            <control type="button" id="903"><width>250</width><height>55</height><label>บัญชี &amp; ตั้งค่า</label><font>font13</font><align>center</align><textcolor>FFE2E8F0</textcolor><focusedcolor>FF080C14</focusedcolor><texturenofocus colordiffuse="FF1E293B">special://xbmc/media/blank.png</texturenofocus><texturefocus colordiffuse="FF10B981">special://xbmc/media/blank.png</texturefocus></control>
        </control>
        <control type="label" id="102"><left>1410</left><top>28</top><width>460</width><height>40</height><align>right</align><font>font12</font><textcolor>FF94A3B8</textcolor><label>RyuStream Ready</label></control>
        <control type="image"><left>60</left><top>135</top><width>270</width><height>405</height><aspectratio>scale</aspectratio><fadetime>200</fadetime><texture>$INFO[Container(5000).ListItem.Art(poster)]</texture></control>
        <control type="label"><left>370</left><top>145</top><width>1450</width><height>65</height><font>font45</font><textcolor>FFFFFFFF</textcolor><label>[B]$INFO[Container(5000).ListItem.Label][/B]</label></control>
        <control type="label"><left>370</left><top>225</top><width>800</width><height>40</height><font>font14</font><textcolor>FF10B981</textcolor><label>[B]TMDb $INFO[Container(5000).ListItem.Rating]   |   $INFO[Container(5000).ListItem.Year][/B]</label></control>
        <control type="textbox"><left>370</left><top>280</top><width>1350</width><height>250</height><font>font13</font><textcolor>FFCBD5E1</textcolor><label>$INFO[Container(5000).ListItem.Plot]</label></control>
        <control type="label" id="103"><left>60</left><top>580</top><width>1000</width><height>40</height><font>font14</font><textcolor>FF10B981</textcolor><label>[B]TRENDING NOW / รายการยอดนิยม[/B]</label></control>
        <control type="panel" id="5000">
            <left>60</left><top>630</top><width>1800</width><height>410</height><orientation>horizontal</orientation><onup>9000</onup>
            <itemlayout width="250" height="390"><control type="image"><left>10</left><top>10</top><width>230</width><height>345</height><aspectratio>scale</aspectratio><texture>$INFO[ListItem.Art(poster)]</texture></control></itemlayout>
            <focusedlayout width="250" height="390">
                <control type="image"><left>3</left><top>3</top><width>244</width><height>359</height><texture colordiffuse="FF10B981">special://xbmc/media/blank.png</texture></control>
                <control type="image"><left>10</left><top>10</top><width>230</width><height>345</height><aspectratio>scale</aspectratio><texture>$INFO[ListItem.Art(poster)]</texture></control>
            </focusedlayout>
        </control>
    </controls>
</window>''')

print("SUCCESS: Created all 3 missing files!")
