#!/usr/bin/env python3
"""Bake original rounded card scrim and circular slider handle.
No network or album art needed, only Pillow (offline asset tool).
"""
from pathlib import Path
from PIL import Image, ImageDraw
A=Path(__file__).resolve().parents[1]/"assets/runtime"
S=3
size=350
mask=Image.new("L",(size*S,size*S))
ImageDraw.Draw(mask).rounded_rectangle((0,0,size*S-1,size*S-1),radius=23*S,fill=255)
scrim=Image.new("RGBA",mask.size,(20,20,20,255))
# A neutral translucent gray inside the rounded card and opaque dark corners.
# Keep the original cover intact and render this independent UI layer above it.
layer=Image.new("RGBA",mask.size)
d=ImageDraw.Draw(layer)
for y in range(size*S):
    opacity=round(120+45*y/(size*S-1))
    d.line((0,y,size*S-1,y),fill=(34,34,36,opacity))
scrim.paste(layer,(0,0),mask)
scrim.resize((350,350),Image.Resampling.LANCZOS).save(A/"player_scrim.png",optimize=True)
dot=Image.new("RGBA",(22*S,22*S))
ImageDraw.Draw(dot).ellipse((1*S,1*S,21*S-1,21*S-1),fill=(248,248,248,255))
dot.resize((22,22),Image.Resampling.LANCZOS).save(A/"slider_dot.png",optimize=True)

ring=Image.new("RGBA",(362*S,362*S))
ImageDraw.Draw(ring).rounded_rectangle((S,S,361*S-1,361*S-1),radius=27*S,outline="#b9daff",width=3*S)
ring.resize((362,362),Image.Resampling.LANCZOS).save(A/"focus_362x362.png",optimize=True)

# Placeholder tiles when Spotify has no cover or the CDN is still loading.
for kind in ("track","playlist"):
    im=Image.new("RGBA",(56*S,56*S),(52,54,57,255))
    d=ImageDraw.Draw(im)
    col=(146,150,155,255)
    if kind=="track":
        d.line((32*S,13*S,32*S,36*S),fill=col,width=4*S)
        d.line((32*S,13*S,43*S,17*S),fill=col,width=4*S)
        d.ellipse((17*S,31*S,34*S,43*S),fill=col)
    else:
        for y in (17,28,39):
            d.ellipse((12*S,(y-2)*S,16*S,(y+2)*S),fill=col)
            d.rounded_rectangle((21*S,(y-2)*S,44*S,(y+2)*S),radius=2*S,fill=col)
    im.resize((56,56),Image.Resampling.LANCZOS).save(A/(kind+"_thumb_placeholder.png"),optimize=True)
