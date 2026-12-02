import io

from PIL import Image

from montage.packages.image_pipeline.composition import compose


def test_source_board_grows_beyond_four_placements_and_whole_fabric_is_small_swatch():
    output=io.BytesIO();Image.new("RGB",(400,300),"#aabacd").save(output,format="PNG")
    source=output.getvalue()
    placements=[]
    for i in range(5):
        placements.append({"region_id":str(i),"mode":"fabric" if i==4 else "detail",
            "scope":"whole" if i==4 else "region","target_view":"front",
            "source_rect":{"x":.1,"y":.1,"w":.5,"h":.5},
            "source_size":[400,300],"rect":{"x":.1+i*.1,"y":.5,"w":.1,"h":.1}})
    guide,board,warnings=compose(source,"front",placements,{str(i):source for i in range(5)})
    with Image.open(io.BytesIO(board)) as image:assert image.size==(2048,1536)
    with Image.open(io.BytesIO(guide)) as image:assert image.size==(1024,1024)
    assert not warnings


def test_back_guide_does_not_duplicate_front_only_artwork():
    output=io.BytesIO()
    front=Image.new("RGB",(1024,1024),"white")
    for x in range(400,625):
        for y in range(400,625):front.putpixel((x,y),(230,0,0))
    front.save(output,format="PNG")
    guide,board,_=compose(output.getvalue(),"front_back",[],{})
    assert board is None
    with Image.open(io.BytesIO(guide)) as image:
        assert image.size==(2048,1024)
        assert image.getpixel((512,512))==(230,0,0)
        assert image.getpixel((1536,512))==(255,255,255)
