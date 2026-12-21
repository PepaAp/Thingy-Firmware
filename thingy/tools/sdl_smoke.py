#!/usr/bin/env python3
"""CPU-only SDL2 smoke test using the real compiled assets (not the Rust app).
Requires a little-endian Linux host with libSDL2 and Pillow.
"""
import ctypes as C, ctypes.util, sys
from pathlib import Path
from PIL import Image,ImageChops
assert sys.byteorder=='little'
lib=ctypes.util.find_library('SDL2-2.0') or ctypes.util.find_library('SDL2')
assert lib,'SDL2 runtime is missing'
s=C.CDLL(lib); P=C.c_void_p; I=C.c_int; U=C.c_uint32
class Rect(C.Structure):_fields_=[('x',I),('y',I),('w',I),('h',I)]
def bind(name,args,result):
    f=getattr(s,name);f.argtypes=args;f.restype=result;return f
init=bind('SDL_Init',[U],I);err=bind('SDL_GetError',[],C.c_char_p)
surface=bind('SDL_CreateRGBSurfaceWithFormat',[U,I,I,I,U],P)
from_pixels=bind('SDL_CreateRGBSurfaceWithFormatFrom',[P,I,I,I,I,U],P)
renderer=bind('SDL_CreateSoftwareRenderer',[P],P)
texture=bind('SDL_CreateTextureFromSurface',[P,P],P)
copy=bind('SDL_RenderCopy',[P,P,P,P],I)
blend=bind('SDL_SetTextureBlendMode',[P,I],I)
read=bind('SDL_RenderReadPixels',[P,P,U,P,I],I)
free=bind('SDL_FreeSurface',[P],None);destroy=bind('SDL_DestroyTexture',[P],None)
destroy_renderer=bind('SDL_DestroyRenderer',[P],None);quit=bind('SDL_Quit',[],None)
def check(v):
    assert v,err().decode(errors='replace');return v
def status(v):assert v==0,err().decode(errors='replace')
fmt=0x16762004 # SDL_PIXELFORMAT_RGBA32 on little endian
root=Path(__file__).resolve().parents[1]
status(init(0))
target=check(surface(0,800,480,32,fmt));r=check(renderer(target))
def draw(name,x=0,y=0):
    im=Image.open(root/'assets/runtime'/f'{name}.png').convert('RGBA')
    raw=(C.c_ubyte*(im.width*im.height*4)).from_buffer_copy(im.tobytes())
    sf=check(from_pixels(raw,im.width,im.height,32,im.width*4,fmt))
    tx=check(texture(r,sf))
    status(blend(tx,1));dst=Rect(x,y,im.width,im.height)
    status(copy(r,tx,None,C.byref(dst)));destroy(tx);free(sf)
try:
    draw('dashboard');draw('focus_154x154',89,53)
    buf=(C.c_ubyte*(800*480*4))();status(read(r,None,fmt,buf,800*4))
    actual=Image.frombytes('RGBA',(800,480),bytes(buf))
    expected=Image.open(root/'previews/dashboard-with-focus.png').convert('RGBA')
    diff=ImageChops.difference(actual.convert('RGB'),expected.convert('RGB'))
    maxdiff=max(mx for _,mx in diff.getextrema())
    assert maxdiff<=4,maxdiff
    actual.save(root/'previews/sdl-software-smoke.png')
    print(f'SDL2 software compositor smoke test passed; maximum RGB channel deviation: {maxdiff}/255.')
finally:
    destroy_renderer(r);free(target);quit()
