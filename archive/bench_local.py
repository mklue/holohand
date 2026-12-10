import json, time, sys, os
import numpy as np, torch
from PIL import Image
Image.MAX_IMAGE_PIXELS = None

SRC = 'nanobanana_depth.jpeg'      # use the gemini-generated depth as subject? no ->
PHOTO = 'shot_src.jpg'             # benchmark on the real photo

def edge_metric(d):
    gx = np.abs(np.diff(d, axis=1)); gy = np.abs(np.diff(d, axis=0))
    rng = d.max() - d.min() or 1
    return float((gx.mean() + gy.mean()) / rng * 100)

def save(d, name):
    d = (d - d.min()) / ((d.max() - d.min()) or 1)
    # bright = near
    Image.fromarray(((1 - d) * 255).astype(np.uint8)).save(name)
    print(f"  saved {name} {d.shape}")

results = {}
img = Image.open(PHOTO).convert('RGB')
MAXD = 2048
# DepthPro requires >= 384*4 on both axes; run it at 1536x864
if max(img.size) > MAXD:
    img.thumbnail((MAXD, MAXD), Image.LANCZOS)
img_dp = img.resize((2016, int(2016*img.height/img.width)), Image.LANCZOS)
print('photo', img.size)

def run_transformers(name, repo, size=None):
    from transformers import AutoImageProcessor, AutoModelForDepthEstimation
    try:
        t0 = time.time()
        proc = AutoImageProcessor.from_pretrained(repo)
        model = AutoModelForDepthEstimation.from_pretrained(repo)
        model.eval()
        inputs = proc(images=img, return_tensors='pt')
        if size:
            inputs['pixel_values'] = torch.nn.functional.interpolate(
                inputs['pixel_values'], size=(size, size), mode='bilinear', align_corners=False)
        t1 = time.time()
        with torch.no_grad():
            out = model(**inputs)
        d = out.predicted_depth
        d = torch.nn.functional.interpolate(d.unsqueeze(1), size=img.size[::-1],
                                            mode='bicubic', align_corners=False)[0, 0].numpy()
        t2 = time.time()
        results[name] = {'load': round(t1-t0, 1), 'infer': round(t2-t1, 1),
                         'edge': round(edge_metric(d), 3), 'shape': list(d.shape)}
        print(f"  {name}: load {t1-t0:.1f}s infer {t2-t1:.1f}s edge {edge_metric(d):.3f} {d.shape}")
        save(d, f'bench_{name}.png')
        return d
    except Exception as e:
        print(f"  {name} FAIL {type(e).__name__}: {str(e)[:200]}")
        results[name] = {'error': f"{type(e).__name__}: {str(e)[:200]}"}
        return None

MODELS = [
 ('marigold-gpu', 'prs-eth/marigold-depth-v1-1'),
]
for name, repo in MODELS:
    print('==', name, repo)
    if name == 'depthpro':
        try:
            from transformers import AutoModelForDepthEstimation
            t0 = time.time()
            model = AutoModelForDepthEstimation.from_pretrained(repo)
            model.eval()
            t1 = time.time()
            x = torch.from_numpy(np.array(img_dp.convert('RGB'))).permute(2,0,1).float()/255.0
            x = x.unsqueeze(0)
            with torch.no_grad():
                out = model(x)
            d = out.predicted_depth[0].numpy() if hasattr(out,'predicted_depth') else out[0][0].numpy()
            torch.cuda.synchronize()
            t2 = time.time()
            results[name] = {'load': round(t1-t0,1), 'infer': round(t2-t1,1),
                             'edge': round(edge_metric(d),3), 'shape': list(d.shape)}
            print(f"  {name}: load {t1-t0:.1f}s infer {t2-t1:.1f}s edge {edge_metric(d):.3f} {d.shape}")
            save(d, f'bench_{name}.png')
        except Exception as e:
            print(f"  {name} FAIL {type(e).__name__}: {str(e)[:300]}")
            results[name] = {'error': f"{type(e).__name__}: {str(e)[:300]}"}
    elif name.startswith('marigold'):
        try:
            from diffusers import MarigoldDepthPipeline
            t0 = time.time()
            pipe = MarigoldDepthPipeline.from_pretrained(repo, dtype=torch.float32).to("cuda")
            t1 = time.time()
            torch.cuda.synchronize()
            out = pipe(img, num_inference_steps=4, ensemble_size=1,
                       processing_resolution=512, match_input_resolution=True)
            d = np.array(out.prediction)
            d = np.squeeze(d)
            if d.ndim != 2:
                d = np.squeeze(d[0])
            print('  marigold raw shape', d.shape)
            torch.cuda.synchronize()
            t2 = time.time()
            results[name] = {'load': round(t1-t0,1), 'infer': round(t2-t1,1),
                             'edge': round(edge_metric(d),3), 'shape': list(d.shape)}
            print(f"  {name}: load {t1-t0:.1f}s infer {t2-t1:.1f}s edge {edge_metric(d):.3f} {d.shape}")
            save(d, f'bench_{name}.png')
        except Exception as e:
            print(f"  {name} FAIL {type(e).__name__}: {str(e)[:300]}")
            results[name] = {'error': f"{type(e).__name__}: {str(e)[:300]}"}
    else:
        run_transformers(name, repo)

json.dump(results, open('bench_results.json', 'w'), indent=2)
print(json.dumps(results, indent=2))
