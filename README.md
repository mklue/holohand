# HolloHand

Photo → 3D relief viewer. Upload an image, get a depth-based mesh you can rotate,
zoom and screenshot — by mouse or by hand in front of a webcam.

![HolloHand: a photo displaced into a depth relief, rotated in the viewer](media/hero.png)

MIT licensed. Runs locally; the image never leaves the machine.

## Install

Requires Python 3.9+ and a GPU with ~6 GB of VRAM.

```bash
git clone https://github.com/mklue/holohand && cd holohand
python3 -m venv .venv
./.venv/bin/pip install -r requirements.txt
```

Marigold (~5.5 GB) downloads on first run and stays resident. About 16 s to load,
then ~1.1 s per image.

## Run

```bash
./.venv/bin/python serve.py 8792
# open http://127.0.0.1:8792/index.html
```

To run it in the background:

```bash
mkdir -p logs
nohup ./.venv/bin/python -u serve.py 8792 > logs/serve.log 2>&1 &
```

Confirmed running when this returns `200`:

```bash
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8792/index.html
```

## Two ways to estimate depth

**GPU server (default).** `serve.py` serves `index.html` and one API route,
`POST /api/depth`, backed by Marigold. Best quality, ~1.1 s per image.

**In-browser fallback.** If the server is not reachable the page falls back to
Depth Anything V2 Small running in WebAssembly. Nothing to install, but it needs
`depthmodel/onnx/model_fp16.onnx`, which is not included in this repository, so the
fallback only works if you supply that file yourself.

If neither path is available the page reports the reason in the status bar rather than
showing an empty view.

## Controls

### Mouse

- **Left-drag on the 3D view** — rotate
- **Wheel** — zoom, clamped 4–120

### Hand (webcam)

Enable the camera and hold one hand in frame. Where the hand sits sets how fast the model
turns; it stops when the hand returns to centre.

| Gesture | Action |
|---|---|
| Open hand, move left/right | Yaw — offset from centre is angular velocity |
| Open hand, move up/down | Pitch (clamped ±1.45 rad) |
| Hand toward camera | Zoom in (continuous proximity, not a pinch) |
| Closed fist | Freeze |

### Keyboard

- **`S`** — save a screenshot as `holohand-<ISO timestamp>.png`

## Files

| File | Role |
|---|---|
| `index.html` | The whole app: renderer, UI, mouse and hand controls, WebAssembly fallback |
| `serve.py` | Static file server plus one API route, `POST /api/depth` |
| `requirements.txt` | Server dependencies (GPU path only) |

## The depth API

```
POST /api/depth
  body:  raw image bytes (jpeg/png)
  200:   {"depth": "<base64 grayscale PNG, bright = NEAR>", "w": 1280, "h": 720, "ms": 1094}
  500:   {"error": "..."}
```

Marigold emits metric depth, where large means far. The server inverts it so the
returned image is **bright = near**, matching the app's depth convention. Anything that
consumes this endpoint must expect bright = near.

## Tuning

Named constants at the top of the script in `index.html`:

| Constant | Effect |
|---|---|
| `MAX_RATE` | Hand turn speed ceiling (rad/s) — the main "feel" dial |
| `DEADZONE` | Hand offset ignored near centre (tremor filter) |
| `ZOOM_RATE` | Hand proximity to zoom speed |
| `ROTATE_SPEED` | Mouse drag sensitivity |
| `ZOOM_STEP` | Mouse wheel zoom per notch |

## Requirements

- Python 3.9+
- A CUDA-capable GPU with at least 6 GB of VRAM for the Marigold server
- `ffmpeg` only if you want the hand-control debug views

Without a GPU the page still loads and the WebAssembly fallback applies, subject to the
model file noted above.

## Licence

MIT. See [LICENSE](LICENSE).
