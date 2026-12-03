"""A scale-free orthographic view of the exported, placed STL, in CAD coordinates."""

from base64 import b64decode, b64encode
from io import BytesIO

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import binary_fill_holes, label


def _normalized(mask):
    crop = mask.crop(mask.getbbox())
    # Preserve aspect ratio rather than fitting x and y independently.
    size = tuple(max(1, round(axis * 240 / max(crop.size))) for axis in crop.size)
    canvas = Image.new('L', (256, 256))
    canvas.paste(crop.resize(size, Image.Resampling.NEAREST), tuple((256 - n) // 2 for n in size))
    return np.asarray(canvas) > 127


def _holes(mask):
    regions, _ = label(binary_fill_holes(mask) & ~mask)
    return int(np.sum(np.bincount(regions.ravel())[1:] >= 24))


def input_view(path, azimuth, elevation, roll, alpha_input=None):
    # OCCT exports binary STL: 80-byte header, count, then normal and three vertices per facet.
    facets = np.fromfile(path, dtype=[('normal', '<f4', 3), ('points', '<f4', (3, 3)), ('attr', '<u2')], offset=84)
    a, e, r = np.radians([azimuth, elevation, roll])
    right = np.array([-np.sin(a), np.cos(a), 0])
    eye = np.array([np.cos(e)*np.cos(a), np.cos(e)*np.sin(a), np.sin(e)])
    up = np.cross(eye, right)
    basis = np.array([right*np.cos(r) + up*np.sin(r), right*np.sin(r) - up*np.cos(r), eye])
    coords = facets['points'] @ basis.T
    xy = coords[:, :, :2]
    low, high = xy.min(axis=(0, 1)), xy.max(axis=(0, 1))
    pixels = np.rint((xy - (high+low)/2) * (480/max(high-low)) + 256).astype(int)
    image = Image.new('RGBA', (512, 512))
    draw = ImageDraw.Draw(image)
    shades = (110 + 100*np.abs(facets['normal'] @ ((eye + up*0.4 + right*0.2)/1.1))).clip(64, 235).astype(int)
    for i in np.argsort(coords[:, :, 2].mean(axis=1)):
        shade = int(shades[i])
        draw.polygon(pixels[i].flatten().tolist(), fill=(shade, shade, shade, 255))
    metric = None
    if alpha_input:
        with Image.open(BytesIO(b64decode(alpha_input, validate=True))) as src:
            if src.width * src.height <= 16_000_000 and 'A' in src.getbands():
                mask = src.getchannel('A').point(lambda n: 255 if n >= 128 else 0)
                box = mask.getbbox()
                if box and box[0] > 0 and box[1] > 0 and box[2] < src.width and box[3] < src.height:
                    target, actual = _normalized(mask), _normalized(image.getchannel('A'))
                    metric = dict(iou=round(float((target & actual).sum() / (target | actual).sum()), 3),
                                  inputHoles=_holes(target), renderHoles=_holes(actual))
    paper = Image.new('RGB', image.size, 'white')
    paper.paste(image, mask=image.getchannel('A'))
    out = BytesIO()
    paper.save(out, format='PNG')
    return dict(png=b64encode(out.getvalue()).decode('ascii'), silhouette=metric)
