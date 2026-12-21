from pathlib import Path
from PIL import Image,ImageOps,ImageDraw
R=Path(__file__).resolve().parents[1]
A=R/'assets/custom'
A.mkdir(exist_ok=True)
im=ImageOps.exif_transpose(Image.open(R/'assets/figma/46-17/imgRectangle37.png')).convert('RGB')
im.info.clear()
for name,size,r in [('full',(760,460),24),('split',(365,426),24),('screen',(800,480),0),('contain',(800,480),0)]:
    if name=='contain':
        fit=ImageOps.contain(im,size,method=Image.Resampling.LANCZOS)
        p=Image.new('RGB',size);p.paste(fit,((size[0]-fit.width)//2,(size[1]-fit.height)//2))
    else:p=ImageOps.fit(im,size,method=Image.Resampling.LANCZOS).convert('RGBA')
    if r:
        m=Image.new('L',size);ImageDraw.Draw(m).rounded_rectangle((0,0,size[0]-1,size[1]-1),radius=r,fill=255);p.putalpha(m)
    p.save(A/f'figma-{name}.png',optimize=True)
Image.open(A/'figma-screen.png').save(A/'figma-photo.png',optimize=True)
# Use the original Figma arrow with transparent background and the specific weather artwork.
arrow=Image.open(R/'assets/figma/74-56/imgTurnBack12.png').convert('RGBA').resize((48,48),Image.Resampling.LANCZOS)
arrow.save(A/'back.png')
# Rounded solid tile and an alpha mask for custom button colors.
S=3
tile=Image.new('RGBA',(125*S,125*S));ImageDraw.Draw(tile).rounded_rectangle((0,0,125*S-1,125*S-1),radius=15*S,fill='white')
tile.resize((125,125),Image.Resampling.LANCZOS).save(A/'tile.png')
# Small photo/weather clock layouts use a 64px atlas, plus the degree glyph.
import math
fontpath=R/'assets/fonts/Poppins-Bold.ttf'
from PIL import ImageFont
for size in [16,20,24,32,64]:
    chars='0123456789:APMCF°- ' if size>=64 else ''.join(chr(c) for c in range(32,127))+''.join(chr(c) for c in range(192,256))+'°ČčĎďĚěĹĺĽľŇňŔŕŘřŠšŤťŮůŽž'
    chars=''.join(dict.fromkeys(chars))
    f=ImageFont.truetype(str(fontpath),size*S);pad=4
    cw=max(math.ceil(max(f.getbbox(c)[2],f.getlength(c))/S) for c in chars)+2*pad
    ch=math.ceil(sum(f.getmetrics())/S)+1;cols=6 if size>=64 else 16
    rows=(len(chars)+cols-1)//cols
    atlas=Image.new('RGBA',(cw*cols*S,ch*rows*S));d=ImageDraw.Draw(atlas);records=[]
    for i,c in enumerate(chars):
        x=i%cols*cw;y=i//cols*ch
        d.text(((x+pad)*S,y*S),c,font=f,anchor='la',fill='white')
        records.append(f'{ord(c)}\t{x}\t{y}\t{cw}\t{ch}\t{f.getlength(c)/S:.4f}\t{pad}')
    out=R/'assets/runtime'
    atlas.resize((cw*cols,ch*rows),Image.Resampling.LANCZOS).save(out/f'font_{size}.png')
    (out/f'font_{size}.tsv').write_text('\n'.join(records)+'\n')
# Rounded control/status row used in the native setup screen.
row=Image.new('RGBA',(530*3,67*3));ImageDraw.Draw(row).rounded_rectangle((0,0,530*3-1,67*3-1),radius=15*3,fill='white');row.resize((530,67),Image.Resampling.LANCZOS).save(A/'row.png')
