#!/usr/bin/env python3
"""HoloHand server: static files + local Marigold GPU depth estimate.

POST /api/depth   body: raw image bytes (jpeg/png)
              -> {"depth": "<base64 grayscale PNG, bright=near>", "w":W, "h":H, "ms":1234}

Run:  .venv/bin/python serve.py [port]
"""
import base64, io, json, os, sys, threading, time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)

REPO = 'prs-eth/marigold-depth-v1-1'
_lock = threading.Lock()
_pipe = None


def get_pipe():
    """Lazily load Marigold once; keep it resident on the GPU."""
    global _pipe
    if _pipe is not None:
        return _pipe
    with _lock:
        if _pipe is not None:
            return _pipe
        import torch
        from diffusers import MarigoldDepthPipeline
        if not torch.cuda.is_available():
            raise RuntimeError('CUDA not available')
        t0 = time.time()
        p = MarigoldDepthPipeline.from_pretrained(REPO, dtype=torch.float16).to('cuda')
        p.set_progress_bar_config(disable=True)
        print(f'[depth] Marigold loaded in {time.time()-t0:.1f}s on {torch.cuda.get_device_name(0)}', flush=True)
        _pipe = p
        return _pipe


def estimate(raw_bytes):
    import numpy as np, torch
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None

    img = Image.open(io.BytesIO(raw_bytes)).convert('RGB')
    # Marigold works at its processing resolution; cap input to keep VRAM sane.
    MAX = 1280
    if max(img.size) > MAX:
        img.thumbnail((MAX, MAX), Image.LANCZOS)

    pipe = get_pipe()
    t0 = time.time()
    with torch.inference_mode():
        out = pipe(img, num_inference_steps=4, ensemble_size=1,
                   processing_resolution=768, match_input_resolution=True)
        d = out.prediction
        torch.cuda.synchronize()
    ms = int((time.time() - t0) * 1000)

    if hasattr(d, 'detach'):
        d = d.detach().float().cpu().numpy()
    d = np.asarray(d, dtype='float32')
    d = np.squeeze(d)          # (1,H,W,1) -> (H,W)
    if d.shape != (img.height, img.width):
        import torch.nn.functional as F
        dt = torch.from_numpy(d)[None, None]
        dt = F.interpolate(dt, size=(img.height, img.width), mode='bilinear', align_corners=False)
        d = dt[0, 0].numpy()

    lo, hi = float(d.min()), float(d.max())
    span = (hi - lo) or 1.0
    # Marigold emits metric depth (larger = farther). Emit bright = near below.
    # Marigold emits METRIC depth: large = FAR. Renderer/app convention is
    # bright = NEAR, so invert here and keep the whole chain consistent.
    norm = (d - lo) / span
    norm = 1.0 - norm
    png = Image.fromarray((norm * 255).astype(np.uint8), mode='L')
    buf = io.BytesIO()
    png.save(buf, format='PNG', optimize=False)
    return {
        'depth': base64.b64encode(buf.getvalue()).decode('ascii'),
        'w': img.width, 'h': img.height, 'ms': ms,
    }


class Handler(SimpleHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, fmt, *a):
        sys.stderr.write(f'{self.address_string()} {fmt % a}\n')

    def _cors(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.send_header('Access-Control-Allow-Methods', 'POST, GET, OPTIONS')

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.send_header('Content-Length', '0')
        self.end_headers()

    def do_POST(self):
        if self.path.split('?')[0] != '/api/depth':
            self.send_error(404)
            return
        try:
            n = int(self.headers.get('Content-Length', 0))
            if n <= 0 or n > 40 * 1024 * 1024:
                raise ValueError('bad content length')
            raw = self.rfile.read(n)
            t0 = time.time()
            res = estimate(raw)
            body = json.dumps(res).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self._cors()
            self.end_headers()
            self.wfile.write(body)
            print(f'[depth] ok {res["w"]}x{res["h"]} {res["ms"]}ms total {int((time.time()-t0)*1000)}ms', flush=True)
        except Exception as e:
            msg = json.dumps({'error': f'{type(e).__name__}: {e}'}).encode()
            self.send_response(500)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(msg)))
            self._cors()
            self.end_headers()
            self.wfile.write(msg)
            print(f'[depth] FAIL {type(e).__name__}: {e}', flush=True)


if __name__ == '__main__':
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8792
    # Warm the model in the background so the first click isn't a 17s wait.
    threading.Thread(target=lambda: (get_pipe()), daemon=True).start()
    print(f'serving {HERE} on :{port}', flush=True)
    ThreadingHTTPServer(('0.0.0.0', port), Handler).serve_forever()
