#!/usr/bin/env python3
"""Generate depth maps from several Depth Anything V2 sizes for side-by-side comparison."""
import sys, time
import numpy as np
from PIL import Image
import torch
from transformers import AutoImageProcessor, AutoModelForDepthEstimation

SIZES = {
    "small": "depth-anything/Depth-Anything-V2-Small-hf",
    "base":  "depth-anything/Depth-Anything-V2-Base-hf",
    "large": "depth-anything/Depth-Anything-V2-Large-hf",
}

src = sys.argv[1] if len(sys.argv) > 1 else "test_photo.jpg"
import os
device = os.environ.get("DA_DEVICE") or ("cuda" if torch.cuda.is_available() else "cpu")
print(f"[cmp] device={device}", flush=True)

img = Image.open(src).convert("RGB")
if max(img.size) > 1024:
    s = 1024 / max(img.size)
    img = img.resize((int(img.width * s), int(img.height * s)), Image.LANCZOS)

results = {}
for key, model_id in SIZES.items():
    t0 = time.time()
    proc = AutoImageProcessor.from_pretrained(model_id)
    model = AutoModelForDepthEstimation.from_pretrained(model_id).to(device).eval()
    inputs = proc(images=img, return_tensors="pt").to(device)
    with torch.no_grad():
        out = model(**inputs).predicted_depth
    d = out.squeeze().float().cpu().numpy()
    d = (d - d.min()) / (d.max() - d.min() + 1e-8)
    d8 = (d * 255).astype(np.uint8)
    Image.fromarray(d8, mode="L").save(f"cmp_{key}.png")
    dt = time.time() - t0
    results[key] = d8
    print(f"[cmp] {key}: {dt:.2f}s", flush=True)
    del model, inputs, out
    torch.cuda.empty_cache()

# build a side-by-side contact sheet, each resized to 512 wide
imgs = [Image.open(f"cmp_{k}.png").convert("RGB").resize((512, 288)) for k in SIZES]
sheet = Image.new("RGB", (512, 288 * 3), "black")
for i, im in enumerate(imgs):
    sheet.paste(im, (0, 288 * i))
sheet.save("cmp_sheet.png")
print("[cmp] wrote cmp_sheet.png (small/base/large top-to-bottom)", flush=True)
