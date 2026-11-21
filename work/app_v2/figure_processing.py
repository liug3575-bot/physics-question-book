"""Remove photographed paper colour without binarising diagram strokes."""
from __future__ import annotations

import cv2
import numpy as np
from PIL import Image


def whiten_paper(image: Image.Image) -> Image.Image:
    """Normalise the paper illumination in RGB and lift near-paper tones to white.

    A flat paper field uses one colour, preserving grey diagram fills. For
    uneven light, closing removes narrow dark strokes from a small illumination
    map. Working in colour preserves coloured ink; no erosion or thresholding
    is applied to the strokes themselves. Original pixels stay untouched.
    """
    image = image.convert('RGB')
    sample = image.copy()
    sample.thumbnail((1000, 1000), Image.Resampling.LANCZOS)
    pixels = np.asarray(sample)
    low, high = np.percentile(pixels, (20, 90), axis=(0, 1))
    # A dark crop has no reliable paper reference. Avoid turning it blank.
    if float(high.mean()) < 80:
        return image.copy()
    if float(np.max(high - low)) <= 8:
        background = np.full_like(pixels, np.rint(high).astype('uint8'))
    else:
        size = max(3, min(61, min(sample.size) // 16)) | 1
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (size, size))
        background = cv2.morphologyEx(pixels, cv2.MORPH_CLOSE, kernel)
        background = cv2.GaussianBlur(background, (0, 0), max(.5, size / 10))
    if sample.size != image.size:
        background = cv2.resize(background, image.size, interpolation=cv2.INTER_LINEAR)
    original = np.asarray(image)
    result = np.empty_like(original)
    # Limit float temporaries even when the source is a large camera image.
    for start in range(0, image.height, 256):
        stop = start + 256
        paper = np.maximum(background[start:stop].astype('float32'), 1)
        normalised = original[start:stop].astype('float32') * (255 / .965) / paper
        result[start:stop] = np.rint(np.clip(normalised, 0, 255)).astype('uint8')
    return Image.fromarray(result)
