"""Garment template catalog. Legacy SVGs remain for existing task references."""

from pathlib import Path

TEMPLATE_ASSET_DIR = Path(__file__).with_name("template_assets")

# Stable keys preserve a designer's explicit choice across upgrades. The images
# are paired front-left/back-right sheets derived from the supplied category set.
TEMPLATE_PAIRS = (
    ("skirt_1", "skirt", None, "半身裙 1"),
    ("sweatshirt_1", "sweatshirt", False, "卫衣 1"),
    ("sweatshirt_2", "sweatshirt", True, "卫衣 2"),
    ("sweatshirt_3", "sweatshirt", True, "卫衣 3"),
    ("sweatshirt_4", "sweatshirt", False, "卫衣 4"),
    ("sweatshirt_5", "sweatshirt", True, "卫衣 5"),
    ("sweatshirt_6", "sweatshirt", False, "卫衣 6"),
    ("coat_1", "coat", False, "外套 1"),
    ("sweater_1", "sweater", None, "毛衣 1"),
    ("short_sleeve_tee_1", "short_sleeve_tee", False, "短袖 T 恤 1"),
    ("short_sleeve_tee_2", "short_sleeve_tee", False, "短袖 T 恤 2"),
    ("short_sleeve_tee_3", "short_sleeve_tee", False, "短袖 T 恤 3"),
    ("short_sleeve_tee_4", "short_sleeve_tee", False, "短袖 T 恤 4"),
    ("vest_1", "vest", None, "背心 1"),
    ("shirt_1", "shirt", None, "衬衫 1"),
    ("dress_1", "dress", None, "连衣裙 1"),
    ("pants_1", "pants", None, "裤子 1"),
    ("long_sleeve_tee_1", "long_sleeve_tee", False, "长袖 T 恤 1"),
    ("long_sleeve_tee_2", "long_sleeve_tee", False, "长袖 T 恤 2"),
)

TEMPLATES = (
    ("vest", None, "背心"),
    ("short_sleeve_tee", False, "短袖 T 恤 · 无帽"),
    ("short_sleeve_tee", True, "短袖 T 恤 · 带帽"),
    ("long_sleeve_tee", False, "长袖 T 恤 · 无帽"),
    ("long_sleeve_tee", True, "长袖 T 恤 · 带帽"),
    ("sweatshirt", False, "卫衣 · 无帽"),
    ("sweatshirt", True, "卫衣 · 带帽"),
    ("sweater", None, "毛衣"),
    ("coat", False, "外套 · 无帽"),
    ("coat", True, "外套 · 带帽"),
    ("shirt", None, "衬衫"),
    ("skirt", None, "半身裙"),
    ("dress", None, "连衣裙"),
    ("pants", None, "裤子"),
)

_SHORT = "M150 72L93 104 44 183 110 213 132 164 124 356Q220 373 316 356L308 164 330 213 396 183 347 104 290 72Q255 99 220 99 185 99 150 72Z"
_LONG = "M148 78L98 104 42 194 82 218 116 166 112 357Q220 372 328 357L324 166 358 218 398 194 342 104 292 78Q257 105 220 105 183 105 148 78Z"
_COAT = "M145 76L98 102 40 210 84 237 118 167 107 360Q220 378 333 360L322 167 356 237 400 210 342 102 295 76Q258 100 220 100 182 100 145 76Z"
_DRESS = "M157 54H283L323 140 380 366Q220 390 60 366L117 140Z"
_SKIRT = "M156 110H284L358 365Q220 386 82 365Z"
_PANTS = "M105 55H335L319 367H239L220 223 201 367H121Z"
_VEST = "M145 77L171 65Q220 91 269 65L295 77L348 112L310 178L324 356Q220 372 116 356L130 178L92 112Z"


def template_svg(category, hooded, view="front"):
    path = {"vest":_VEST,"short_sleeve_tee": _SHORT, "long_sleeve_tee": _LONG,"sweatshirt":_LONG,
            "sweater":_LONG,"coat": _COAT,"shirt":_LONG,
            "skirt":_SKIRT,"dress": _DRESS, "pants": _PANTS}[category]
    hood = ('<path d="M153 77 Q151 20 220 15 Q289 20 287 77 L258 98 Q220 65 182 98Z" '
            'fill="#e9e4df" stroke="#545b63" stroke-width="2"/>' if hooded else "")
    details = {
        "vest": '<path d="M177 72Q220 101 263 72M124 350Q220 367 316 350"/>',
        "short_sleeve_tee": '<path d="M178 78Q220 119 262 78M124 350Q220 368 316 350"/>',
        "long_sleeve_tee": '<path d="M179 84Q220 115 261 84M114 352Q220 366 326 352"/>',
        "sweatshirt": '<path d="M179 84Q220 115 261 84M114 352Q220 366 326 352M112 337Q220 354 328 337"/>',
        "sweater": '<path d="M179 84Q220 115 261 84M114 352Q220 366 326 352M112 337Q220 354 328 337"/>',
        "coat": '<path d="M171 81L220 137 269 81M220 137V370M120 268L160 276 154 320 116 313M280 276L320 268 324 313 286 320"/>',
        "shirt": '<path d="M178 78L220 113 262 78M220 113V357M176 82L196 119 220 113M264 82L244 119 220 113"/>',
        "skirt": '<path d="M156 110H284M82 365Q220 383 358 365"/>',
        "dress": '<path d="M157 54Q220 81 283 54M117 140Q220 166 323 140"/>',
        "pants": '<path d="M105 79H335M220 55V223M134 101Q155 128 179 105M260 105Q285 128 310 101"/>',
    }[category]
    if view=="back":
        details={
            "vest": '<path d="M177 72Q220 96 263 72M124 350Q220 367 316 350"/>',
            "short_sleeve_tee": '<path d="M178 78Q220 105 262 78M124 350Q220 368 316 350"/>',
            "long_sleeve_tee": '<path d="M179 84Q220 105 261 84M114 352Q220 366 326 352"/>',
            "sweatshirt": '<path d="M179 84Q220 105 261 84M114 352Q220 366 326 352M112 337Q220 354 328 337"/>',
            "sweater": '<path d="M179 84Q220 105 261 84M114 352Q220 366 326 352M112 337Q220 354 328 337"/>',
            "coat": '<path d="M171 81Q220 104 269 81M112 353Q220 371 328 353"/>',
            "shirt": '<path d="M179 84Q220 103 261 84M114 352Q220 366 326 352"/>',
            "skirt": '<path d="M156 110H284M82 365Q220 383 358 365"/>',
            "dress": '<path d="M157 54Q220 77 283 54M117 140Q220 164 323 140"/>',
            "pants": '<path d="M105 79H335M220 55V223"/>',
        }[category]
    elif view!="front":raise ValueError("invalid_template_view")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 440 420" width="440" height="420">'
            f'{hood}<path d="{path}" fill="#f3f0eb" stroke="#535b62" stroke-width="2"/>'
            f'<g fill="none" stroke="#838992" stroke-width="1.5">{details}</g></svg>').encode("utf-8")
