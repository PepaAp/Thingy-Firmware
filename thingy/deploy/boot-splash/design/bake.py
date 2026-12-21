"""Generate native-resolution splash layers using the Thingy Figma design tokens."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

root = Path(__file__).resolve().parents[1]
out = root / "theme"
out.mkdir(exist_ok=True)
bg = (32, 33, 37)
blue = (42, 120, 248)
track = (12, 14, 18)
white = (255, 255, 255)
titlefont = ImageFont.truetype(str(root / "design/Poppins-Bold.ttf"), 50)
messagefont = ImageFont.truetype(str(root / "design/Poppins-ExtraLightItalic.ttf"), 40)
messages = [
    ("Warming up", "the vibes…"),
    ("Good things", "take a second…"),
    ("Getting things", "ready…"),
    ("Tuning in", "to the moment…"),
    ("Making a little", "magic…"),
]
background = Image.new("RGB", (800,480), bg)
ImageDraw.Draw(background).text((400,53),"Thingy",fill=blue,font=titlefont,anchor="ma")
background.save(out / "background.png")

def message_image(lines):
    im = Image.new("RGB",(800,130),bg)
    d = ImageDraw.Draw(im)
    for i, line in enumerate(lines):
        d.text((400, 9 + 60*i), line, font=messagefont, fill=white, anchor="ma")
    return im

def progress_image(step):
    # Pre-render small, anti-aliased layers; no font engine or expensive redraw on Pi.
    S = 4
    im = Image.new("RGB",(686*S,25*S),bg)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0,0,686*S-1,25*S-1), radius=10*S, fill=track)
    if step:
        width = max(15, round(678*step/40))
        d.rounded_rectangle((4*S,5*S,(4+width)*S-1,20*S-1),
                            radius=min(7.5,width/2)*S,fill=blue)
    return im.resize((686,25),Image.Resampling.LANCZOS)

for i, lines in enumerate(messages):
    message_image(lines).save(out / f"message-{i}.png")
for i in range(41):
    progress_image(i).save(out / f"bar-{i}.png")

def render(i, step):
    im = background.copy()
    im.paste(message_image(messages[i]), (0,170))
    im.paste(progress_image(step), (57,356))
    return im

# Minimal initial fill, then Plymouth follows its measured/estimated boot progress.
early = render(0, 0)
early.save(root / "early-preview.png")
early = early.quantize(colors=224, method=Image.Quantize.MEDIANCUT,
                       dither=Image.Dither.NONE).convert("RGB")
early.save(root / "splash.tga", format="TGA")
early.transpose(Image.Transpose.FLIP_TOP_BOTTOM).save(root / "splash-flipped.tga",format="TGA")
# Preview every message with a representative progress position. Actual progress varies.
sheet = Image.new("RGB",(800,480*len(messages)),bg)
for i in range(len(messages)):
    sheet.paste(render(i, 8+7*i),(0,480*i))
sheet.save(root / "message-preview.png")
