"""Deterministic, temporary references for an annotated source region.

The input is the display-oriented copy that matches saved region coordinates;
the original image bytes are never modified.
"""
import io
import math
from dataclasses import dataclass

from PIL import Image, ImageDraw


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    w: float
    h: float


def pixel_box(rect, width, height):
    values=(rect.x,rect.y,rect.w,rect.h)
    if (width<=0 or height<=0 or not all(math.isfinite(v) for v in values)
            or rect.x<0 or rect.y<0 or rect.w<=0 or rect.h<=0
            or rect.x+rect.w>1+1e-9 or rect.y+rect.h>1+1e-9):
        raise ValueError("INVALID_REGION")
    box=(max(0,math.floor(rect.x*width)),max(0,math.floor(rect.y*height)),
         min(width,math.ceil((rect.x+rect.w)*width)),
         min(height,math.ceil((rect.y+rect.h)*height)))
    if box[2]-box[0]<8 or box[3]-box[1]<8:
        raise ValueError("REGION_TOO_SMALL")
    return box


def reference_images(display_bytes, rect, label):
    """Return (marked full image, context crop) as PNG bytes for one request."""
    if not label or len(label)>3 or not label.isascii() or not label.isalnum():
        raise ValueError("INVALID_LABEL")
    with Image.open(io.BytesIO(display_bytes)) as source:
        image=source.convert("RGB")
    left,top,right,bottom=pixel_box(rect,*image.size)
    pad_x=max(12,round((right-left)*.2))
    pad_y=max(12,round((bottom-top)*.2))
    close=image.crop((max(0,left-pad_x),max(0,top-pad_y),
                      min(image.width,right+pad_x),min(image.height,bottom+pad_y)))
    marked=image.copy()
    draw=ImageDraw.Draw(marked)
    stroke=max(2,round(min(marked.size)/350))
    draw.rectangle((left,top,right-1,bottom-1),outline=(218,43,63),width=stroke)
    label_top=max(0,top-18)
    draw.rectangle((left,label_top,min(image.width,left+26),min(image.height,label_top+18)),fill=(218,43,63))
    draw.text((left+5,label_top+2),label,fill=(255,255,255))
    outputs=[]
    for img in (marked,close):
        stream=io.BytesIO();img.save(stream,format="PNG");outputs.append(stream.getvalue())
    return tuple(outputs)
