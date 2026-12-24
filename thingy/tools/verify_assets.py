#!/usr/bin/env python3
"""Verify the offline graphics package and compose runtime-like previews.
Does not claim to run the Rust executable.
"""
from pathlib import Path
from PIL import Image, ImageDraw
import json,re,math
P=Path(__file__).resolve().parents[1]
A=P/'assets/runtime'; F=P/'assets/figma'; V=P/'previews'
layers=['dashboard','deck','spotify','song','recent','clock','settings','app_settings','clock_settings','device','wifi_settings','reset_settings','language_settings','timezone_settings']
for name in layers:
    with Image.open(A/f'{name}.png') as im: assert im.size==(800,480),name;im.verify()
themed=[x for x in layers if x not in ('spotify','song','recent')]
for theme in ('dark','light'):
    for lang in ('en','cs','nl'):
        for name in themed:
            with Image.open(A/'appearance'/f'{theme}-{lang}'/f'{name}.png') as im:
                assert im.size==(800,480),(theme,lang,name)
                im.verify()
placements=json.loads((A/'placements.json').read_text())
for item in placements:
    p=F/item['asset'];assert p.is_file() and p.stat().st_size>0,p
    x,y,w,h=item['rect'];assert x>=0 and y>=0 and x+w<=800 and y+h<=480,item
used={a['asset'] for a in placements}|{'42-21/imgPlay11.png','42-19/imgPause1.png'}
all_originals={str(p.relative_to(F)) for p in F.rglob('*') if p.is_file()}
# Keep the retired original mute artwork for design provenance, not runtime rendering.
retired={'42-21/imgVector.svg'}
assert all_originals == used|retired, f'Missing asset composition: {all_originals-used-retired}; unexpected: {used-all_originals}'
for name in ['skip_previous','skip_next']:
    with Image.open(A/f'{name}.png') as im:
        assert im.size==(40,40),name
        im.verify()
for name in ("heart_outline","heart_filled"):
    with Image.open(A/f"{name}.png") as im:
        assert im.size==(32,32) and im.mode=="RGBA",name
        assert im.getchannel("A").getextrema()==(0,255),name
for name,size in [("player_scrim",(350,350)),("slider_dot",(22,22)),("focus_362x362",(362,362)),("track_thumb_placeholder",(56,56)),("playlist_thumb_placeholder",(56,56))]:
    with Image.open(A/f"{name}.png") as im:
        assert im.size==size,name
        im.verify()
with Image.open(A/"player_scrim.png").convert("RGBA") as mask:
    assert mask.getpixel((0,0))[3]==255
    assert 0<mask.getpixel((175,175))[3]<255
sizes={(int(x),int(y)) for x,y in re.findall(r'focus_(\d+)x(\d+)\.png',' '.join(p.name for p in A.glob('focus_*')))}
assert {(154,154),(137,137),(165,165),(362,362),(383,54),(108,48),(189,48),(542,79),(60,60),(56,48),(72,72)}<=sizes
for name,size in [("figma-full",(760,460)),("figma-split",(365,426)),("figma-screen",(800,480)),("figma-contain",(800,480)),("figma-photo",(800,480)),("back",(48,48)),("tile",(125,125)),("row",(530,67))]:
    with Image.open(P/"assets/custom"/f"{name}.png") as im:
        assert im.size==size,name
        assert "exif" not in im.info,name
        im.verify()
atlas={}
for tsv in A.glob('font_*.tsv'):
    size=int(tsv.stem.removeprefix('font_')); png=Image.open(tsv.with_suffix('.png')).convert('RGBA')
    assert max(png.size)<=2048,(size,png.size)
    m={}
    for l in tsv.read_text().splitlines():
        c,x,y,w,h,adv,pad=l.split('\t'); x,y,w,h,pad=map(int,(x,y,w,h,pad))
        assert x>=0 and y>=0 and x+w<=png.width and y+h<=png.height
        m[chr(int(c))]=(x,y,w,h,float(adv),pad)
    atlas[size]=(png,m)
def text(im,value,size,x,y,align='center'):
    png,m=atlas[size]
    width=sum(m[c][4] for c in value)
    fx=x-width/2 if align=='center' else (x-width if align=='right' else x)
    for c in value:
        ax,ay,w,h,adv,pad=m[c]
        im.alpha_composite(png.crop((ax,ay,ax+w,ay+h)),(round(fx)-pad,y))
        fx+=adv
def overlay(im,name,x,y):im.alpha_composite(Image.open(A/f'{name}.png').convert('RGBA'),(x,y))
def base(n):return Image.open(A/f'{n}.png').convert('RGBA')
d=base('dashboard');overlay(d,'focus_154x154',89,53);d.save(V/'dashboard-with-focus.png')
c=base('clock');text(c,'13:33',128,400,122);text(c,'13th Oct',32,400,273);c.save(V/'clock-runtime-layout.png')
s=base('song');text(s,'10:47',20,65,25);overlay(s,'play',361,341);overlay(s,'progress_cap',56,438);overlay(s,'progress_cap',340,438);ImageDraw.Draw(s).rectangle((61,438,344,447),fill='white');text(s,'1:34',15,55,450);overlay(s,'focus_72x72',355,335);s.save(V/'song-runtime-layout.png')
# Verify scrollable list textures exactly match the geometry used by SDL.
for i in range(12):
    with Image.open(A/f'recent_row_{i}.png') as im:
        assert im.size==(530,67),i
        im.verify()
def recent_layout(scroll):
    assert 0<=scroll<=616
    im=base('recent');text(im,'10:47',20,65,25)
    for i in range(12):
        y=104+i*77-scroll; top=max(98,y); bottom=min(413,y+67)
        if bottom>top:
            row=Image.open(A/f'recent_row_{i}.png').convert('RGBA')
            im.alpha_composite(row.crop((0,top-y,530,bottom-y)),(135,top))
    draw=ImageDraw.Draw(im); thumb=315*4//12
    y=98+(315-thumb)*scroll//616
    draw.rectangle((680,98,682,412),fill=(43,45,50,255))
    draw.rectangle((680,y,682,y+thumb-1),fill=(123,128,137,255))
    return im
recent_layout(0).save(V/'recent-first.png')
recent_layout(298).save(V/'recent-scrolled.png')
sp=base('spotify');text(sp,'10:47',20,65,25)
sp.save(V/'spotify-home.png')
# Preview the same integer-offset slide composition used by render.rs.
mid=Image.new('RGBA',(800,480))
mid.alpha_composite(base('dashboard').crop((400,0,800,480)),(0,0))
mid.alpha_composite(base('settings').crop((0,0,400,480)),(400,0))
mid.save(V/'slide-midpoint.png')
raw=sum(Image.open(p).width*Image.open(p).height*4 for p in A.glob('*.png'))
print(f'OK: {len(layers)} full-screen layers, {len(all_originals)} individual Figma assets, {len(placements)} verified placements, {len(atlas)} font atlases.')
print(f'Texture payload if all textures are RGBA8888: {raw/1024/1024:.2f} MiB (not measured process RSS or GPU overhead).')
print('Previews generated from the same graphics files and coordinates as the Rust renderer.')
