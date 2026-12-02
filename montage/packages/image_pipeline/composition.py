"""Local, deterministic base, spatial guide, and source-board preparation."""
import io
from math import ceil
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps
import resvg_py

from montage.packages.image_pipeline.reference import Rect,reference_images

STYLE_REFERENCE_DIR=Path(__file__).resolve().parents[1]/"ai_gateway"/"assets"/"style_references"
STYLE_REFERENCE_FILES={
    "vest":"vest.jpg", "short_sleeve_tee":"short_sleeve_tee.jpg",
    "long_sleeve_tee":"long_sleeve_tee.jpg", "sweatshirt":"sweatshirt.jpg",
    "sweater":"sweater.png", "coat":"coat.jpg", "shirt":"shirt.png",
    "skirt":"skirt.png", "pants":"pants.jpg", "dress":"dress.jpg",
    "other":"other.jpg",
}


def style_reference_path(category):
    return STYLE_REFERENCE_DIR/STYLE_REFERENCE_FILES[category]


def append_style_reference(source_board_png,category):
    """Append a clearly separated style-only example without adding a fourth API image."""
    with Image.open(style_reference_path(category)) as raw:
        example=ImageOps.exif_transpose(raw).convert("RGB")
    panel=Image.new("RGB",(2048,900),"white")
    example.thumbnail((1990,810),Image.Resampling.LANCZOS)
    panel.paste(example,((2048-example.width)//2,60+(810-example.height)//2))
    draw=ImageDraw.Draw(panel)
    draw.rectangle((8,8,2040,892),outline="#a6aab5",width=3)
    draw.text((22,20),"STYLE EXAMPLE ONLY - rendering, outlines and white background; not garment content",
              fill="#292d36")
    if source_board_png is None:return png_bytes(panel)
    with Image.open(io.BytesIO(source_board_png)) as board:
        output=Image.new("RGB",(2048,board.height+panel.height),"white")
        output.paste(board.convert("RGB"),(0,0))
        output.paste(panel,(0,board.height))
    return png_bytes(output)


def png_bytes(image):
    stream=io.BytesIO()
    image.convert("RGB").save(stream,format="PNG")
    return stream.getvalue()


def raster_base(content,mime):
    if mime=="image/svg+xml":
        content=resvg_py.svg_to_bytes(svg_string=content.decode("utf-8"))
    with Image.open(io.BytesIO(content)) as source:
        image=ImageOps.exif_transpose(source).convert("RGBA")
    background=Image.new("RGBA",image.size,"white")
    background.alpha_composite(image)
    out=Image.new("RGB",(1024,1024),"white")
    image=background.convert("RGB")
    image.thumbnail((940,900),Image.Resampling.LANCZOS)
    out.paste(image,((1024-image.width)//2,(1024-image.height)//2))
    return png_bytes(out)


def combine_bases(front_png,back_png=None):
    if back_png is None:return front_png
    with Image.open(io.BytesIO(front_png)) as front,Image.open(io.BytesIO(back_png)) as back:
        out=Image.new('RGB',(2048,1024),'white')
        out.paste(front.convert('RGB').resize((1024,1024)),(0,0))
        out.paste(back.convert('RGB').resize((1024,1024)),(1024,0))
    return png_bytes(out)


def _fit(image,size):
    out=Image.new("RGB",size,"white")
    image=image.convert("RGB")
    image.thumbnail((size[0]-20,size[1]-20),Image.Resampling.LANCZOS)
    out.paste(image,((size[0]-image.width)//2,(size[1]-image.height)//2))
    return out


def compose(base_png,view_mode,placements,source_bytes):
    """Return guide PNG, source board PNG (or None), and visible warnings."""
    if len(placements)>32:raise ValueError("TOO_MANY_PLACEMENTS")
    with Image.open(io.BytesIO(base_png)) as raw:base=raw.convert("RGB")
    views=["front","back"] if view_mode=="front_back" else ["front"]
    guide=Image.new("RGB",(1024*len(views),1024),"white")
    draw=ImageDraw.Draw(guide)
    for index,view in enumerate(views):
        if view=="front":guide.paste(base.crop((0,0,1024,1024)),(index*1024,0))
        elif base.width>=2048:
            guide.paste(base.crop((1024,0,2048,1024)),(index*1024,0))
        else:
            # A front photograph can include a chest print. Copying it into the
            # rear slot would falsely instruct the model to repeat that print.
            draw.rectangle((index*1024+50,60,index*1024+974,930),
                           outline="#b7bdc8",width=3)
            draw.text((index*1024+76,88),
                      "BACK VIEW: derive structure from front; do not copy front-only graphics",
                      fill="#40444c")
        draw.text((index*1024+20,970),view.upper()+" GUIDE ONLY",fill="#555c69")
    if not placements:return png_bytes(guide),None,[]
    sources=list(dict.fromkeys(p['region_id'] for p in placements))
    board=Image.new("RGB",(2048,512*ceil(len(sources)/2)),"white")
    board_draw=ImageDraw.Draw(board)
    warnings=[]
    for index,region_id in enumerate(sources):
        p=next(item for item in placements if item['region_id']==region_id)
        label=f"S{index+1}"
        source=source_bytes[p["region_id"]]
        rect=Rect(**p["source_rect"])
        overview,crop=reference_images(source,rect,label)
        with Image.open(io.BytesIO(overview)) as img:context=_fit(img,(490,420))
        with Image.open(io.BytesIO(crop)) as img:detail=_fit(img,(490,420))
        bx=(index%2)*1024;by=(index//2)*512
        board.paste(context,(bx+16,by+58));board.paste(detail,(bx+518,by+58))
        board_draw.text((bx+18,by+18),f"{label}  {p['mode']}  {p['scope']}",fill="#292d36")
        board_draw.rectangle((bx+8,by+8,bx+1016,by+504),outline="#a6aab5",width=2)
        if (rect.w*p["source_size"][0]<128 or rect.h*p["source_size"][1]<128):
            warnings.append(f"{label}: SOURCE_DETAIL_LOW_RESOLUTION")
    for index,p in enumerate(placements):
        label=f"P{index+1}"
        source=source_bytes[p["region_id"]]
        rect=Rect(**p["source_rect"])
        _,crop=reference_images(source,rect,label)
        target=p["rect"]
        offset=views.index(p["target_view"])*1024
        if p["mode"]=="fabric" and p["scope"]=="whole":
            x1,y1,x2,y2=offset+20,850,offset+190,970
            draw.text((x1,y1-22),f"{label} FABRIC WHOLE",fill="#31569c")
        else:
            x1=offset+round(target["x"]*1024);y1=round(target["y"]*1024)
            x2=offset+round((target["x"]+target["w"])*1024)
            y2=round((target["y"]+target["h"])*1024)
        with Image.open(io.BytesIO(crop)) as patch:
            if x2>x1 and y2>y1:
                fitted=_fit(patch,(x2-x1,y2-y1))
                if p.get('rotation_deg'):
                    turned=fitted.convert('RGBA').rotate(-p['rotation_deg'],Image.Resampling.BICUBIC,
                        expand=True,fillcolor=(0,0,0,0))
                    guide.paste(turned,(x1+(fitted.width-turned.width)//2,
                                        y1+(fitted.height-turned.height)//2),turned)
                else:guide.paste(fitted,(x1,y1))
        draw.rectangle((x1,y1,x2-1,y2-1),outline="#315ed8",width=3)
        draw.text((x1+4,y1+4),label,fill="#c51d38",stroke_width=1,stroke_fill="white")
    return png_bytes(guide),png_bytes(board),warnings
