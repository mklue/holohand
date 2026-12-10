#!/usr/bin/env python3
"""Depth Anything V2 -> greyscale depth PNG, matching how depthmap.html reads depth
(red channel, white = near, black = far)."""

import sys
import numpy as np
from PIL import Image
import torch
from transformers import AutoImageProcessor, AutoModelForDepthEstimation

MODEL = "depth-anything/Depth-Anything-V2-Small-hf"
device = "cuda" if torch.cuda.is_available() else "cpu"
print(f"[depth] device={device} model={MODEL}", flush=True)

processor = AutoImageProcessor.from_pretrained(MODEL)
model = AutoModelForDepthEstimation.from_pretrained(MODEL).to(device).eval()

for path in sys.argv[1:]:
    img = Image.open(path).convert("RGB")
    # cap size so CPU run stays fast
    if max(img.size) > 1024:
        s = 1024 / max(img.size)
        img = img.resize((int(img.width * s), int(img.height * s)), Image.LANCZOS)

    inputs = processor(images=img, return_tensors="pt").to(device)
    with torch.no_grad():
        out = model(**inputs).predicted_depth  # (1,H,W)

    d = out.squeeze().float().cpu().numpy()
    d = (d - d.min()) / (d.max() - d.min() + 1e-8)
    d8 = (d * 255).astype(np.uint8)

    out_path = path.rsplit(".", 1)[0] + "_depth.png"
    Image.fromarray(d8, mode="L").save(out_path)
    print(f"[depth] {path} {img.size} -> {out_path}", flush=True)
