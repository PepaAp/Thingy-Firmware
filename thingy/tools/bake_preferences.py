#!/usr/bin/env python3
"""Bake localized, native-size static layers from Thingy's original Figma assets.
Only the active appearance is loaded into GPU memory by the Rust renderer.
Requires Pillow and Inkscape on the development machine, not on the Pi.
"""
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont,ImageOps
from functools import lru_cache
import tempfile,subprocess,math

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'assets/runtime'; F=ROOT/'assets/figma'; P=ROOT/'previews'
S=3
FONT=ROOT/'assets/fonts/Poppins-Bold.ttf'
@lru_cache(None)
def font(n):return ImageFont.truetype(str(FONT),n*S)
def pos(x,y):return round(x*S),round(y*S)
@lru_cache(None)
def original(node,name,w,h):
    p=F/node/name
    if p.suffix=='.svg':
        with tempfile.TemporaryDirectory(dir=ROOT/'assets') as td:
            out=Path(td)/'r.png'
            subprocess.run(['inkscape',str(p),'--export-filename='+str(out),'--export-dpi=288'],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            with Image.open(out) as im:return ImageOps.fit(im.convert('RGBA'),(w*S,h*S),Image.Resampling.LANCZOS)
    with Image.open(p) as im:return ImageOps.fit(im.convert('RGBA'),(w*S,h*S),Image.Resampling.LANCZOS)
def img(im,node,name,x,y,w,h,tint=None):
    a=original(node,name,w,h)
    if tint:
        source=a
        a=Image.new('RGBA',a.size,tint);a.putalpha(source.getchannel('A'))
    im.alpha_composite(a,pos(x,y))
def rect(im,x,y,w,h,r,c):
    ImageDraw.Draw(im).rounded_rectangle((*pos(x,y),*pos(x+w-1/S,y+h-1/S)),radius=r*S,fill=c)
def text(im,x,y,s,n,color,align='left',maxw=None):
    if maxw:
        while font(n).getlength(s)>maxw*S and n>12:n-=1
        assert font(n).getlength(s)<=maxw*S,(s,n,maxw)
    ImageDraw.Draw(im).text(pos(x,y),s,font=font(n),fill=color,anchor={'left':'la','center':'ma','right':'ra'}[align])

strings={
'en':dict(settings='Settings',dark='Dark Mode',app='App Settings',language='Language',device='Device Information',zone='TimeZone',reset='Reset',wifi='WiFi information',clock='Clock',deck='Console Deck',picture='Picture Frame',weather='Weather',format='24 Hour clock',authors='Authors:',firmware='Firmware:',dev='Device:',title_reset='Reset settings?',reset_copy=['Restore Thingy’s default preferences.','Wi-Fi and Spotify stay untouched.'],cancel='Cancel',reset_btn='Reset',wifi_copy=['Wi-Fi information is read-only.','Change networks in Raspberry Pi OS.'],zones=['System','Prague','Brussels','Amsterdam','London','New York','Tokyo']),
'cs':dict(settings='Nastavení',dark='Tmavý režim',app='Nastavení aplikací',language='Jazyk',device='Informace o zařízení',zone='Časové pásmo',reset='Obnovit',wifi='Informace o Wi-Fi',clock='Hodiny',deck='Console Deck',picture='Fotorámeček',weather='Počasí',format='24hodinový formát',authors='Autoři:',firmware='Firmware:',dev='Zařízení:',title_reset='Obnovit nastavení?',reset_copy=['Obnoví se výchozí nastavení Thingy.','Wi-Fi a Spotify zůstanou beze změny.'],cancel='Zrušit',reset_btn='Obnovit',wifi_copy=['Informace o Wi-Fi jsou pouze ke čtení.','Síť změňte v Raspberry Pi OS.'],zones=['Systém','Praha','Brusel','Amsterdam','Londýn','New York','Tokio']),
'nl':dict(settings='Instellingen',dark='Donkere modus',app='App-instellingen',language='Taal',device='Apparaatinformatie',zone='Tijdzone',reset='Resetten',wifi='Wifi-informatie',clock='Klok',deck='Console Deck',picture='Fotolijst',weather='Weer',format='24-uursklok',authors='Auteurs:',firmware='Firmware:',dev='Apparaat:',title_reset='Instellingen resetten?',reset_copy=['Herstel de standaardinstellingen van Thingy.','Wifi en Spotify blijven ongewijzigd.'],cancel='Annuleren',reset_btn='Resetten',wifi_copy=['Wifi-informatie is alleen-lezen.','Wijzig het netwerk in Raspberry Pi OS.'],zones=['Systeem','Praag','Brussel','Amsterdam','Londen','New York','Tokio']),
}
for dark in [True,False]:
    bg='#202125' if dark else '#f1f3f7'
    fg='#ffffff' if dark else '#202834'
    label='#9fa2a7' if dark else '#525e70'
    card='#404957' if dark else '#dfe5ef'
    field='#5a6474' if dark else '#c6d0df'
    danger='#e07878' if dark else '#a92c3f'
    arrow=None if dark else fg
    for lng,t in strings.items():
        dest=OUT/'appearance'/f'{"dark" if dark else "light"}-{lng}';dest.mkdir(parents=True,exist_ok=True)
        def layer():return Image.new('RGBA',(800*S,480*S),bg)
        def save(im,key):
            result=im.resize((800,480),Image.Resampling.LANCZOS)
            result.save(dest/(key+'.png'),optimize=True)
            if dark and lng=='en':result.save(OUT/(key+'.png'),optimize=True)
        def header(node,title):
            im=layer()
            img(im,node,'imgTurnBack11.png',714,16,48,48,arrow)
            text(im,400,17,title,40,fg,'center',maxw=590)
            return im
        def row(im,y,caption,x=214,w=371):
            rect(im,x,y,w,42,10,card);text(im,x+15,y+8,caption,17,fg,maxw=w-29)
        # Exact native Figma icon geometry; only the semantic text and background palette vary.
        im=layer();node='41-44'
        for x,y,e,i,caption,cx,ix in [
          (95,59,'imgEllipse7.svg','imgImageedit262187254431.png',t['deck'],165,125),
          (329,59,'imgEllipse6.svg','imgSpotify11.png','Spotify',400,360),
          (563,59,'imgEllipse5.svg','imgImageedit673267548131.png',t['weather'],633,594),
          (95,261,'imgEllipse4.svg','imgImageedit348293222211.png',t['clock'],165,126),
          (329,261,'imgEllipse3.svg','imgImageedit788922215081.png',t['picture'],399,360),
          (563,261,'imgEllipse2.svg','imgImageedit822913400551.png',t['settings'],633,594)]:
            img(im,node,e,x,y,142,142);img(im,node,i,ix,y+31,80,80)
            text(im,cx,y+151,caption,20,label,'center',maxw=220)
        save(im,'dashboard')
        im=layer();img(im,'74-56','imgTurnBack12.png',714,16,48,48,arrow);save(im,'clock')
        im=layer()
        for y in [27,177,327]:
            for x in [50,223,396,569]:
                rect(im,x,y,125,125,15,'#424242' if dark else '#d3d9e3')
                a=original('46-17','imgRectangle37.png',125,125)
                a=a.copy();mask=Image.new('L',a.size);ImageDraw.Draw(mask).rounded_rectangle((0,0,a.width-1,a.height-1),radius=15*S,fill=255)
                from PIL import ImageChops
                a.putalpha(ImageChops.multiply(a.getchannel('A'),mask));im.alpha_composite(a,pos(x,y))
        img(im,'46-17','imgTurnBack12.png',722,16,48,48,arrow);save(im,'deck')
        im=header('20-70',t['settings'])
        for cap,y in zip([t['dark'],t['app'],t['language'],t['device'],t['zone']],[101,160,219,278,337]):row(im,y,cap,216,371)
        for y in (227,345):
            rect(im,433,y,150,26,10,field)
            d=ImageDraw.Draw(im);d.line([pos(560,y+10),pos(565,y+15),pos(570,y+10)],fill=fg,width=2*S,joint='curve')
        for x,w,cap in [(202,96,t['reset']),(312,177,t['wifi']),(503,96,{'en':'Sleep','cs':'Uspat','nl':'Slaapstand'}[lng])]:
            rect(im,x,415,w,36,10,card);text(im,x+w/2,420,cap,16,danger if x==202 else fg,'center',maxw=w-12)
        save(im,'settings')
        im=header('60-10',t['app']);node='60-10'
        for x,e,i,cap,ix,cx in [
          (56,'imgEllipse4.svg','imgImageedit262187254431.png',t['deck'],86,126),
          (238,'imgEllipse3.svg','imgImageedit348293222211.png',t['clock'],269,309),
          (422,'imgEllipse2.svg','imgImageedit788922215081.png',t['picture'],453,492),
          (604,'imgEllipse5.svg','imgImageedit673267548131.png',t['weather'],635,674)]:
            img(im,node,e,x,169,142,142);img(im,node,i,ix,200,80,80)
            text(im,cx,320,cap,20,label,'center',maxw=172)
        save(im,'app_settings')
        im=header('76-79',t['clock']);row(im,135,t['format']);save(im,'clock_settings')
        im=header('76-12',t['device'])
        for y,cap in zip([139,191,245,299,353],['Wi-Fi','IPv4:',t['dev'],t['authors'],t['firmware']]):row(im,y,cap)
        text(im,578,307,'Kyano & Josef',17,fg,'right');save(im,'device')
        im=header('20-70',t['language'])
        for i,cap in enumerate(['English','Čeština','Nederlands']):row(im,135+i*59,cap)
        save(im,'language_settings')
        im=header('20-70',t['zone'])
        for i,cap in enumerate(t['zones']):row(im,94+i*54,cap)
        save(im,'timezone_settings')
        im=header('20-70',t['title_reset'])
        for y,cap in zip([192,230],t['reset_copy']):text(im,400,y,cap,20,fg,'center',maxw=690)
        for x,cap,col in [(210,t['cancel'],fg),(412,t['reset_btn'],danger)]:
            rect(im,x,360,177,36,10,card);text(im,x+88.5,365,cap,17,col,'center')
        save(im,'reset_settings')
        im=header('20-70',t['wifi'])
        row(im,139,'Wi-Fi');row(im,191,'IPv4:')
        for y,cap in zip([267,306],t['wifi_copy']):text(im,400,y,cap,17,label,'center',maxw=720)
        save(im,'wifi_settings')

# Tiny, transparent radio assets shared by all themes.
for on in (True,False):
    a=Image.new('RGBA',(22*S,22*S));d=ImageDraw.Draw(a)
    d.ellipse((S,S,21*S-1,21*S-1),outline='#8bafde' if on else '#8996a8',width=2*S)
    if on:d.ellipse((5*S,5*S,17*S-1,17*S-1),fill='#2a78f8')
    a.resize((22,22),Image.Resampling.LANCZOS).save(OUT/('radio_on.png' if on else 'radio_off.png'))
# Ensure small language selector and 40px translated placeholders can show accents.
for size in [15,40]:
    chars=''.join(chr(c) for c in range(32,127))+''.join(chr(c) for c in range(192,256))+'ČčĎďĚěĹĺĽľŇňŔŕŘřŠšŤťŮůŽž'
    f=font(size);pad=4
    cell_w=max(math.ceil(max(f.getbbox(c)[2],f.getlength(c))/S) for c in chars)+2*pad
    cell_h=math.ceil(sum(f.getmetrics())/S)+1
    cols=16;rows=(len(chars)+cols-1)//cols
    atlas=Image.new('RGBA',(cell_w*cols*S,cell_h*rows*S));d=ImageDraw.Draw(atlas);records=[]
    for i,c in enumerate(chars):
        x=i%cols*cell_w;y=i//cols*cell_h
        d.text(pos(x+pad,y),c,font=f,anchor='la',fill='white')
        records.append(f'{ord(c)}\t{x}\t{y}\t{cell_w}\t{cell_h}\t{f.getlength(c)/S:.4f}\t{pad}')
    atlas.resize((cell_w*cols,cell_h*rows),Image.Resampling.LANCZOS).save(OUT/f'font_{size}.png')
    (OUT/f'font_{size}.tsv').write_text('\n'.join(records)+'\n')
print('Baked six theme/language appearance sets.')
