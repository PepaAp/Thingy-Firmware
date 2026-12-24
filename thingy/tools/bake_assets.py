#!/usr/bin/env python3
"""Offline compositor: builds static UI layers directly from original Figma assets.
Never uses a screenshot as an implementation asset. Requires Pillow and Inkscape.
All display geometry is in the design's native 800x480 pixels.
"""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps
import subprocess, tempfile, json, sys
from functools import lru_cache

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'assets/runtime'
PRE=ROOT/'previews'
OUT.mkdir(exist_ok=True,parents=True); PRE.mkdir(exist_ok=True,parents=True)
S=3
BG='#202125'; MUSIC='#141414'; WHITE='#ffffff'; LABEL='#9fa2a7'; CARD='#404957'
FONT=ROOT/'assets/fonts/Poppins-Bold.ttf'
placements=[]
@lru_cache(None)
def font(size): return ImageFont.truetype(str(FONT),round(size*S))
def scale(box): return tuple(round(v*S) for v in box)
def rgba(color):
    from PIL import ImageColor
    return ImageColor.getcolor(color,'RGBA')
def layer(color=BG): return Image.new('RGBA',(800*S,480*S),rgba(color))
def rect(im,x,y,w,h,r,c,blur=0):
    lay=Image.new('RGBA',im.size)
    ImageDraw.Draw(lay).rounded_rectangle(scale((x,y,x+w-1/S,y+h-1/S)),radius=r*S,fill=rgba(c))
    if blur: lay=lay.filter(ImageFilter.GaussianBlur(blur*S))
    im.alpha_composite(lay)
def txt(im,x,y,s,size=20,color=WHITE,align='left',shadow=False):
    f=font(size); d=ImageDraw.Draw(im); anchor={'left':'la','center':'ma','right':'ra'}[align]
    if shadow:
        l=Image.new('RGBA',im.size); ImageDraw.Draw(l).text(scale((x,y+4)),s,font=f,anchor=anchor,fill=(0,0,0,64))
        im.alpha_composite(l.filter(ImageFilter.GaussianBlur(3*S)))
    d.text(scale((x,y)),s,font=f,anchor=anchor,fill=rgba(color))
def ink(im,x,y,s,size,color=WHITE,align='center'):
    """Position glyph ink by its visual top (used for Figma's compressed clock line height)."""
    f=font(size); b=f.getbbox(s)
    txt(im,x,y-b[1]/S,s,size,color,align)
@lru_cache(None)
def original(node,name):
    f=ROOT/'assets/figma'/node/name
    assert f.exists() and f.stat().st_size>0, f
    if f.suffix=='.svg':
        # Render the full original SVG at its own intrinsic aspect ratio.
        with tempfile.TemporaryDirectory(dir=ROOT/'assets') as td:
            out=Path(td)/'r.png'
            subprocess.run(['inkscape',str(f),'--export-filename='+str(out),'--export-dpi=288'],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            with Image.open(out) as p: return p.convert('RGBA')
    with Image.open(f) as p: return p.convert('RGBA')
def img(im,node,name,x,y,w,h,*,corner=0,rotate=0,flip_y=False):
    assert x>=0 and y>=0 and x+w<=800 and y+h<=480,(node,name,x,y,w,h)
    a=original(node,name)
    a=ImageOps.fit(a,(round(w*S),round(h*S)),Image.Resampling.LANCZOS)
    if flip_y: a=ImageOps.flip(a)
    if rotate: a=a.rotate(-rotate, resample=Image.Resampling.BICUBIC)
    if corner:
        mask=Image.new('L',a.size); ImageDraw.Draw(mask).rounded_rectangle((0,0,a.width-1,a.height-1),radius=corner*S,fill=255)
        from PIL import ImageChops
        a.putalpha(ImageChops.multiply(a.getchannel('A'),mask))
    im.alpha_composite(a,scale((x,y)))
    placements.append({'asset':f'{node}/{name}','rect':[x,y,w,h],'rotation':rotate,'flip_y':flip_y,'corner':corner})
def save(im,name):
    im.resize((800,480),Image.Resampling.LANCZOS).save(OUT/(name+'.png'),optimize=True)
def back(im,node,name,x=27,y=23):
    img(im,node,name,x,y,48,48)
def header(im,node,name,title):
    back(im,node,name); txt(im,400,17,title,40,align='center',shadow=True)
def switch(im,x,y,on=True):
    rect(im,x,y,43,22,15,'#8bafde' if on else '#5a6474')
    rect(im,x+(21 if on else 0),y,22,22,15,WHITE)

# Dashboard V5 / 41:44
node='41-44'; im=layer()
items=[(95,59,'imgEllipse7.svg','imgImageedit262187254431.png','Console Deck',165,125),
       (329,59,'imgEllipse6.svg','imgSpotify11.png','Spotify',399.5,360),
       (563,59,'imgEllipse5.svg','imgImageedit673267548131.png','Weather',633,594),
       (95,261,'imgEllipse4.svg','imgImageedit348293222211.png','Clock',165.5,126),
       (329,261,'imgEllipse3.svg','imgImageedit788922215081.png','Picture Frame',399,360),
       (563,261,'imgEllipse2.svg','imgImageedit822913400551.png','Settings',633.5,594)]
for x,y,e,i,label,cx,ix in items:
    img(im,node,e,x,y,142,142); img(im,node,i,ix,y+31,80,80)
    txt(im,cx,y+151,label,20,LABEL,'center')
save(im,'dashboard')

# Clock / 74:56 (dynamic time and date deliberately not baked)
im=layer(); back(im,'74-56','imgTurnBack12.png',714,16); save(im,'clock')
ink(im,399.5,161,'13:33',128); ink(im,399.5,283,'13th Oct',32)
im.resize((800,480),Image.Resampling.LANCZOS).save(PRE/'clock-static.png')

# Settings / 20:70
node='20-70'; im=layer(); header(im,node,'imgTurnBack11.png','Settings')
for n,(label,y) in enumerate(zip(['Dark Mode','App Settings','Language','Device Information','TimeZone'],[101,160,219,278,337])):
    rect(im,216,y,371,42,10,CARD); txt(im,231,y+8,label,17)
switch(im,530,111)
for x,y,w,label,tx in [(491,227,91.565,'English',501),(457,345,125.565,'Brussel',466)]:
    rect(im,x,y,w,26,10,'#5a6474'); txt(im,tx,y+4,label,12)
    img(im,node,'imgChatGptImage25Nov20252028214.png',560,y+8,11,11,rotate=90,flip_y=True)
for x,w,t,sz in [(258,96,'Reset',16),(364,177,'Reconfigure WiFi',17)]:
    rect(im,x,415,w,36,10,CARD); txt(im,x+w/2,420,t,sz,'#d26060','center')
save(im,'settings')

node='60-10'; im=layer(); header(im,node,'imgTurnBack11.png','App Settings')
for x,e,i,label,ix,cx in [
    (238,'imgEllipse3.svg','imgImageedit348293222211.png','Clock',269,308.5),
    (422,'imgEllipse5.svg','imgImageedit673267548131.png','Weather',453,492)]:
    img(im,node,e,x,169,142,142); img(im,node,i,ix,200,80,80); txt(im,cx,320,label,20,LABEL,'center')
save(im,'app_settings')

im=layer(); header(im,'76-79','imgTurnBack11.png','Clock')
rect(im,214,135,371,42,10,CARD); txt(im,224,143,'24 Hour clock',17); save(im,'clock_settings')

im=layer(); header(im,'76-12','imgTurnBack11.png','Device Information')
for y,label in zip([139,191,245,299,353],['Wifi','IpV4:','Device:','Authors:','Firmware:']):
    rect(im,214,y,371,42,10,CARD); txt(im,221,y+8,label,17)
txt(im,578,307,'Kyano & Josef',17,align='right'); save(im,'device')

# Console deck / 46:17
node='46-17'; im=layer()
for y in [27,177,327]:
    for x in [50,223,396,569]:
        rect(im,x,y,125,125,15,'#424242'); img(im,node,'imgRectangle37.png',x,y,125,125,corner=15)
back(im,node,'imgTurnBack12.png',722,16); save(im,'deck')

# Spotify home / 42:19
node='42-19'; im=layer(MUSIC)
rect(im,429,48,350,400,35,'#c4c4c4',blur=1.25)
txt(im,604,99,'Song name',36,'#dfdfdf','center',shadow=True)
txt(im,604,158,'Artist',24,'#dfdfdf','center',shadow=True)
img(im,node,'imgVector.svg',376,16,48,48)
for x,y,c,n,ix,iy in [(54,101,'#337f60','imgHeart21.png',98,151),(236,101,'#3a3566','imgSearch1.png',280,145),(54,276,'#293c67','imgListText1.png',98,319),(236,276,'#d75805','imgHistory1.png',280,319)]:
    rect(im,x,y,153,153 if y==101 else 152,20,c); img(im,node,n,ix,iy,66,66)
img(im,node,'imgForwardButton1.png',482,285,40,40,rotate=180)
img(im,node,'imgForwardButton1.png',686,285,40,40,flip_y=True)
img(im,node,'imgPause1.png',574,265,60,60)
rect(im,504,362,200,10,5,'#2e2e2f'); rect(im,504,362,85.465,10,5,WHITE)
txt(im,471,355,'1:34',15,align='center'); txt(im,737.5,355,'3:23',15,align='center')
# Added for Thingy's touch navigation; reuse the original back-arrow asset.
img(im,'74-56','imgTurnBack12.png',730,4,40,40)
save(im,'spotify')

# Spotify song / 42:21; static elements only, playback controls and times at runtime.
node='42-21'; im=layer(MUSIC); back(im,node,'imgTurnBack13.png',714,16)
img(im,node,'imgVector1.svg',376,16,48,48)
rect(im,62,72,260,257,18,'#c4c4c4'); txt(im,192,147,'album',36,'#000000','center'); txt(im,192,201,'cover',36,'#000000','center')
txt(im,497,102,'Fast Car',36,'#dfdfdf','center'); txt(im,497,161,'Tracy Chapman',24,'#dfdfdf','center')
img(im,node,'imgForwardButton1.png',93,351,40,40,rotate=180)
img(im,node,'imgForwardButton1.png',649,351,40,40,flip_y=True)
img(im,node,'imgGroup40.svg',729,77,30,262)
rect(im,56,438,688,10,5,'#2e2e2f'); txt(im,743.5,450,'3:23',15,align='center')
save(im,'song')

def sprite(node,name,size,out):
    a=original(node,name)
    ImageOps.fit(a,size,Image.Resampling.LANCZOS).save(OUT/(out+'.png'))
sprite('42-21','imgPlay11.png',(60,60),'play')
sprite('42-19','imgPause1.png',(60,60),'pause')
# Both states use the original Figma Liked Songs heart silhouette.
heart=original('42-19','imgHeart21.png').convert('RGBA').getchannel('A')
heart=heart.crop(heart.getbbox()).resize((128,114),Image.Resampling.LANCZOS)
mask=Image.new('L',(144,144))
mask.paste(heart,(8,15))
inner=mask.filter(ImageFilter.MinFilter(17))
from PIL import ImageChops
for name,color,alpha in [('heart_filled','#1db954',mask),('heart_outline','#ffffff',ImageChops.subtract(mask,inner))]:
    icon=Image.new('RGBA',mask.size,color)
    icon.putalpha(alpha)
    icon.resize((32,32),Image.Resampling.LANCZOS).save(OUT/(name+'.png'),optimize=True)

a=ImageOps.fit(original('42-21','imgForwardButton1.png'),(40,40),Image.Resampling.LANCZOS)
a.rotate(180).save(OUT/'skip_previous.png')
ImageOps.flip(a).save(OUT/'skip_next.png')

# Recent play list / 121:3
# Keep the original header fixed, and rasterize rows independently so they can
# scroll. The first four rows are exactly the Figma demo; the rest are labeled
# sample items (no live Spotify data).
node='121-3'; im=layer(MUSIC); back(im,node,'imgTurnBack13.png',714,16); img(im,node,'imgVector.svg',376,16,48,48)
save(im,'recent')
for i in range(12):
    row=layer(MUSIC)
    rect(row,135,104,530,67,15,'#40495794')
    img(row,node,'imgRectangle54.png' if i%2==0 else 'imgRectangle55.png',140,109,56,57,corner=15)
    if i<4:
        txt(row,286.5,116,'U dikke mama',20,align='center'); txt(row,232,146,'MOMOE',10,align='center')
    else:
        txt(row,212,116,f'Demo item {i+1:02d}',20); txt(row,212,146,'Sample track',10)
    row.resize((800,480),Image.Resampling.LANCZOS).crop((135,104,665,171)).save(OUT/f'recent_row_{i}.png',optimize=True)

# Ring highlight: pre-rendered at native sizes, alpha is animated in SDL.
for w,h,r in [(154,154,77),(137,137,19),(165,165,25),(362,362,27),(383,54,14),(108,48,14),(189,48,14),(542,79,20),(60,60,16),(56,48,14),(72,72,36)]:
    out=Image.new('RGBA',(w*S,h*S)); d=ImageDraw.Draw(out)
    d.rounded_rectangle((1*S,1*S,(w-1)*S-1,(h-1)*S-1),radius=r*S,outline='#b9daff',width=3*S)
    out.resize((w,h),Image.Resampling.LANCZOS).save(OUT/f'focus_{w}x{h}.png')
# Small rounded toggle overlays used by clock settings.
for on in (True,False):
    a=Image.new('RGBA',(43*S,22*S)); d=ImageDraw.Draw(a); d.rounded_rectangle((0,0,43*S-1,22*S-1),radius=11*S,fill='#8bafde' if on else '#5a6474')
    x=21 if on else 0; d.ellipse((x*S,0,(x+22)*S-1,22*S-1),fill=WHITE)
    a.resize((43,22),Image.Resampling.LANCZOS).save(OUT/('toggle_on.png' if on else 'toggle_off.png'))
(OUT/'placements.json').write_text(json.dumps(placements,indent=2))
# Asset review contact sheet, made from the compiled backgrounds, not Figma screenshots.
names=['dashboard','deck','spotify','recent','settings','app_settings','clock_settings','device']
sheet=Image.new('RGB',(800,480*2),(24,24,24))
for i,n in enumerate(names):
    p=Image.open(OUT/(n+'.png')).convert('RGBA')
    if n=='recent':
        for j in range(4):
            p.alpha_composite(Image.open(OUT/f'recent_row_{j}.png').convert('RGBA'),(135,104+j*77))
    p=p.convert('RGB').resize((400,240),Image.Resampling.LANCZOS)
    sheet.paste(p,((i%2)*400,(i//2)*240))
sheet.save(PRE/'static-layers.jpg',quality=94)
subprocess.run([sys.executable,str(ROOT/'tools/bake_player.py')],check=True)
print(f'Baked {len(list(OUT.glob("*.png")))} textures, {len(placements)} original asset placements.')
# Rasterized glyph atlas. Only characters needed by dynamic labels; no FreeType or
# SDL_ttf dependency at runtime. All glyphs use the same Poppins Bold file.
import math
for size in [15,17,20,24,32,40,128]:
    chars='0123456789:' if size==128 else ''.join(chr(c) for c in range(32,127))
    if size in (17,20,24,32):
        chars+=''.join(chr(c) for c in range(192,256))+'ČčĎďĚěĹĺĽľŇňŔŕŘřŠšŤťŮůŽž'
    f=font(size); pad=4
    cell_w=max(math.ceil(max(f.getbbox(c)[2],f.getlength(c))/S) for c in chars)+2*pad
    cell_h=math.ceil(sum(f.getmetrics())/S)+1
    cols=6 if size==128 else 16
    rows=(len(chars)+cols-1)//cols
    atlas=Image.new('RGBA',(cell_w*cols*S,cell_h*rows*S))
    draw=ImageDraw.Draw(atlas)
    records=[]
    for i,c in enumerate(chars):
        x=i%cols*cell_w; y=i//cols*cell_h
        draw.text(scale((x+pad,y)),c,font=f,anchor='la',fill=WHITE)
        records.append(f'{ord(c)}\t{x}\t{y}\t{cell_w}\t{cell_h}\t{f.getlength(c)/S:.4f}\t{pad}')
    atlas.resize((cell_w*cols,cell_h*rows),Image.Resampling.LANCZOS).save(OUT/f'font_{size}.png')
    (OUT/f'font_{size}.tsv').write_text('\n'.join(records)+'\n')
cap=Image.new('RGBA',(10*S,10*S))
ImageDraw.Draw(cap).ellipse((0,0,10*S-1,10*S-1),fill=WHITE)
cap.resize((10,10),Image.Resampling.LANCZOS).save(OUT/'progress_cap.png')

# Final localized/theme layers and the expanded glyph atlases.
subprocess.run([sys.executable,str(ROOT/"tools/bake_preferences.py")],check=True)

subprocess.run([sys.executable,str(ROOT/"tools/bake_custom.py")],check=True)
