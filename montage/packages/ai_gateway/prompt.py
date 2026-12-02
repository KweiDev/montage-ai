"""Immutable Stage 4 prompt contract; all user content is data."""
import re

PROMPT_VERSION="flat-garment-v5-category-style-reference"

VISUAL_CONTRACT="""Create ONE single-colour flat 2D children's garment design sheet on a pure white background. Use clean, consistent thin outlines, flat colour fills, readable garment panels and seams. Match the drawing technique shown in the category-matched STYLE EXAMPLE ONLY panel of Image 3: clear contours, flat fills, no light-and-shade modelling and no garment wrinkles. The example is NOT a design brief. Never infer a cute theme, motif, print, palette, multiple colourways, garment construction, or extra decoration from it. The selected base and the designer's placements and instructions determine the actual design. Do not invent cast shadows, highlights, gradients, glossy effects, photographic lighting, dimensional folds or a 3D product look. Preserve authentic fabric or print texture only where the selected material calls for it. Show only the garment and decorations physically attached to it. Exclude children, models, mannequins, hangers, lifestyle scenes, 3D views, separate scarves or bags, reference circles, source thumbnails, letters, selection boxes, arrows, material notes and explanatory text."""


def safe_text(value,limit=4000):
    if not isinstance(value,str) or len(value)>limit or any(ord(c)<32 and c not in "\n\t" for c in value):
        raise ValueError("INVALID_DESIGN_TEXT")
    return value.replace("<","&lt;").replace(">","&gt;")


def generate_prompt(task,placements):
    view="one front at left and matching back at right" if task["view_mode"]=="front_back" else "front only"
    lines=[]
    sources=list(dict.fromkeys(item['region_id'] for item in placements))
    for index,item in enumerate(placements,1):
        rect=item["rect"]
        coords=",".join(f"{rect[k]:.4f}" for k in ("x","y","w","h"))
        instruction=safe_text(item.get("instruction", "")) or "preserve the selected detail"
        lines.append(f"P{index}: design_feature_number={item.get('display_no') or index}; "
                     f"feature_group={item.get('feature_group_id') or item['placement_id']}; "
                     f"source_tile=S{sources.index(item['region_id'])+1}; type={item['mode']}; scope={item['scope']}; "
                     f"view={item['target_view']}; rect=({coords}); clockwise_rotation_degrees={item.get('rotation_deg',0):.1f}; "
                     f"instruction={instruction}")
    placement_text="\n".join(lines) or "No added detail or fabric placements; use the chosen base and garment instruction only."
    return f"""{VISUAL_CONTRACT}

TASK
Category: {task['category']}. Wearer: {task['gender']}. Age group: {task['age_band']}. Launch season: {task['launch_season']}.
View: {view}. Exactly ONE colourway.
Designer garment instruction: {safe_text(task.get('garment_instruction','')) or 'none'}.

INPUT IMAGES
Image 1 is the selected template or approved flattened whole-garment base. In two-view mode its LEFT panel is front and RIGHT panel is back. Follow each panel's silhouette and construction. Preserve the base garment's recognisable design except where the designer specifies changes. For category Other, follow the designer's specific garment description while using the selected base.
Image 2 is the spatial composition guide. It conveys relative positions and size, not artwork or UI marks.
Image 3 is the source and style board. Each S-numbered tile, when present, shows the marked original-image context and an enlarged crop. A source appears only once even if used in several placements. Each P-numbered placement below points to its S tile. Ignore the photo background. The separately labelled category-matched STYLE EXAMPLE ONLY panel at the end of Image 3 controls outline and flat-rendering technique only. Its actual garment, silhouette, motifs, text, colours, cute or other theme, number of examples and colourways must never be copied or inferred as requirements.

PLACEMENTS
{placement_text}
Render every placement instance, even when placements share a feature_group or source. Placement coordinates are normalised separately inside their named front/back panel. The rotation is clockwise in screen coordinates. Instances in one feature_group are one designed detail repeated across the garment, not separate products; apply its local instruction consistently while respecting each instance's indicated position, scale, rotation and view. Isolate each marked detail, remove background interference, and complete unclear edges from the visible outline. An empty local instruction means preserve its recognisable shape, pattern, texture and colour. For scope=whole fabric, apply the material to relevant garment panels; the small swatch is a guide, not a giant patch. Preserve construction lines.

CONSISTENCY
If front and back are requested, show the SAME garment in ONE result: front on the left, back on the right, same scale and aligned hems. Shared visible collar, cuffs, hem, sleeves, material and colour must match exactly. A detail specified for only one view remains in that view; shared construction must stay physically coherent. Do not copy a front-only graphic to the back unless requested. A mirrored instance on the back uses the matching wearer side despite reversed screen direction. Keep both views equally scaled and separated.

CHECK SILENTLY
Correct category and view count; exactly one colourway; every placement present at its marked relative position; duplicate instances all present; fabric scope respected; shared front/back details consistent; flat fills with no invented shadow or lighting; no source-board labels or reference marks in the final image. Return exactly ONE complete bitmap image, no prose."""


def refine_prompt(overall,regions,spatial_mode="guide",image_size=None):
    if not safe_text(overall,4000).strip() and not regions:
        raise ValueError("REFINE_INSTRUCTION_REQUIRED")
    if spatial_mode not in ("guide","seedream_bbox"):
        raise ValueError("INVALID_REFINE_SPATIAL_MODE")
    lines=[]
    for index,region in enumerate(regions):
        instruction=safe_text(region["instruction"],2000).strip()
        if not instruction:raise ValueError("REFINE_REGION_INSTRUCTION_REQUIRED")
        label=chr(65+index)
        rect=region["rect"]
        if spatial_mode=="seedream_bbox":
            x1=round(rect["x"]*999);y1=round(rect["y"]*999)
            x2=round((rect["x"]+rect["w"])*999)
            y2=round((rect["y"]+rect["h"])*999)
            location=f"Image 1 <bbox>{x1} {y1} {x2} {y2}</bbox>"
        else:
            coords=",".join(f"{rect[k]:.4f}" for k in ("x","y","w","h"))
            location=f"Image 2 box {label}, rect=({coords})"
        lines.append(f"{label}: edit the named detail within {location}. Designer instruction: {instruction}")
    image_note=("Only Image 1, the previous complete result, is sent to the model. "
                "The marked guide is for designer review and is NOT a second model input."
                if spatial_mode=="seedream_bbox" else
                "Image 2 is a temporary marked copy of Image 1. Its lettered boxes locate edits only; "
                "never reproduce its marks in the output.")
    size_note=(f"Image 1 is {image_size[0]}x{image_size[1]} pixels. Keep the same aspect ratio and arrangement."
               if image_size else "Keep Image 1's aspect ratio and arrangement.")
    return f"""You are making a faithful, limited edit to an existing children's garment flat design.
Image 1 is the approved master. Edit it; do not redesign or restyle the garment.
{image_note} {size_note}

AUTHORIZED CHANGES
Overall designer instruction: {safe_text(overall).strip() or 'none'}.
Local designer instructions:\n{chr(10).join(lines) or 'none'}

EDITING RULES
Apply only the explicit changes above. A local instruction affects its named detail in its box. An overall instruction affects only the garment parts it names. Where both address the same part, follow the more specific local instruction.
If asked to recolour the main body, recolour only the corresponding front and back body panels. Preserve the existing outline, seams, construction, pockets, lettering, prints, attached trims, positions, shapes, proportions and recognisable details. Do not recolour collar, cuffs, hem or other parts unless the designer asks for them.
Do not add, strengthen, shift or repaint lighting, shadows, highlights, gradients, folds, fabric texture or three-dimensional effects. Keep any existing texture and tonal relationships as they are. Do not invent decorations or improve the style on your own.
The front remains on the left and the back on the right, at the same scale and with the same whitespace as Image 1. When a changed construction feature or continuous fabric is visible on both sides, update that same feature consistently on both views. A front-only chest graphic does not appear on the back unless explicitly requested.
Keep exactly ONE colourway. Preserve everything not explicitly named. Do not draw boxes, letters, annotations, thumbnails, people, mannequins or separate styling accessories.

CHECK SILENTLY before output: every requested edit is present; unrelated design details and lighting are unchanged; shared front/back features match; the layout is stable. Return exactly ONE complete bitmap image, no prose."""
