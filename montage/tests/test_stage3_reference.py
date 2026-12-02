import io

import pytest
from PIL import Image

from montage.packages.image_pipeline.reference import Rect,pixel_box,reference_images


def test_temporary_references_keep_source_and_expand_context():
    source=io.BytesIO()
    Image.new("RGB",(200,100),(240,240,240)).save(source,format="PNG")
    before=source.getvalue()
    marked,crop=reference_images(before,Rect(.25,.2,.5,.6),"A")
    assert source.getvalue()==before
    with Image.open(io.BytesIO(marked)) as image:
        assert image.size==(200,100)
        assert image.getpixel((50,20))!=(240,240,240)
    with Image.open(io.BytesIO(crop)) as image:
        assert image.size==(140,84)
    assert pixel_box(Rect(.25,.2,.5,.6),200,100)==(50,20,150,80)


@pytest.mark.parametrize("rect",[Rect(-.1,0,.2,.2),Rect(.9,0,.2,.2),Rect(0,0,.01,.2),Rect(float('nan'),0,.3,.3)])
def test_reference_rejects_invalid_or_tiny_regions(rect):
    with pytest.raises(ValueError):pixel_box(rect,200,100)
