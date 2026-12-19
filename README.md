# HolloHand

Photo → 3D relief viewer. Upload an image, get a depth-based mesh you can rotate,
zoom and screenshot — by mouse or by hand in front of a webcam.

**Status: working and complete (2026-12-09).**

![HolloHand: a photo displaced into a depth relief, rotated in the viewer](media/hero.png)

---

## Run it

```bash
git clone https://github.com/mklue/hollohand && cd hollohand
python3 -m venv .venv && ./.venv/bin/pip install -r requirements.txt
./.venv/bin/python serve.py 8792       # first run loads Marigold onto the GPU (~16 s)
# open http://127.0.0.1:8792/index.html
```

Marigold (~5.5 GB) downloads on first run and then stays resident on the GPU. ~1.1 s per image.


### GPU conflict with Kintsugi-27B (measured 2026-12-09)

HolloHand holds **~5.5 GB VRAM** (Marigold, fp16). Kintsugi-27B needs **~10.5 GB**.
On the 12 GB RTX 3060 **they cannot both be resident** — starting one while the
other is loaded will OOM.

Swap order to serve Kintsugi:

```bash
kill <holohand-pid>                    # or pkill -f 'serve.py 8792'
systemctl --user start kintsugi        # ~90 s to load, then :8081 answers
```

Swap back to HolloHand:

```bash
systemctl --user stop kintsugi
mkdir -p logs
nohup ./.venv/bin/python -u serve.py 8792 > logs/serve.log 2>&1 &
```

**Verify, don't assume.** After starting:
- HolloHand: `curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8792/index.html` → 200
- Kintsugi: `curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8081/health` → 200

A portal on `:8792` returns **502** whenever the Python process is down — the portal
listener survives, the upstream does not.

### Model is Marigold, not Depth Anything V2

`serve.py` loads `prs-eth/marigold-depth-v1-1` (see `REPO`). Anywhere this project is
described as using Depth Anything V2 is **stale**: Depth Anything appears only in the
browser fallback path.

If the GPU server isn't running, the page **falls back to an in-browser ONNX model**
automatically — slower and lower quality, but it never hard-fails.

---

## Architecture

Two files matter:

| File | Role |
|---|---|
| `index.html` | Single-file app: Three.js renderer, UI, mouse + hand controls, in-browser fallback |
| `serve.py` | Static file server + one API route, `POST /api/depth` |

### The depth API

```
POST /api/depth
  body:  raw image bytes (jpeg/png)
  200:   {"depth": "<base64 grayscale PNG, bright = NEAR>", "w": 1280, "h": 720, "ms": 1094}
  500:   {"error": "..."}
```

**The sign convention is load-bearing.** Marigold emits *metric* depth — large = far.
The server inverts it so the PNG is **bright = near**, matching the app's
`Depth image is bright = near` checkbox. If you ever touch that inversion, invert it back.

> History: the server originally emitted bright=far while claiming bright=near. The app
> inverted again, so the mesh looked plausible but the depth map itself was upside down.
> Fixed 2026-12-09 by adding `norm = 1.0 - norm` in `serve.py`.

### Rendering

`buildMesh()` samples the depth buffer into a `gw × gh` grid (long edge ≈ 320), stores it
in `positions[3v+2]`, and eases toward a `dragTarget` rotation each frame. Camera distance
is driven by `state.zoom` (camera z = `zoom × 2.4`).

---

## Controls

### Mouse
- **Left-drag on the 3D view** → rotate (0.006 rad/px)
- **Wheel** → zoom, clamped 4–120 (`ZOOM_STEP = 1.12` per notch)
- Bound to the WebGL canvas only, so side-panel sliders never spin the model.

### Hand (webcam)
Enable the camera; hold one hand in frame. **Rate control** — where the hand sits sets
how fast it turns; it stops when the hand returns to centre.

| Gesture | Action |
|---|---|
| Open hand, move left/right | Yaw — offset from centre = angular velocity |
| Open hand, move up/down | Pitch (clamped ±1.45 rad) |
| Hand toward camera | Zoom in (continuous proximity, not a pinch) |
| **Closed fist** | Freeze / let go |

A squared response curve means fine control near centre and speed only at the edge.

> History: the original code did `dragTarget.y += dx * sensitivity` every frame, adding a
> *position* to an *angle*. Holding still integrated into runaway spin — measured 688°/s.
> Replaced 2026-12-09 with velocity integration (`rad/s × dt`).

---

## Tuning knobs

All in `index.html`, all named constants:

| Constant | Line ~ | Effect |
|---|---|---|
| `MAX_RATE = 1.1` | 920 | **Hand turn speed ceiling (rad/s).** The main "feel" dial — lower = calmer. |
| `DEADZONE = 0.09` | 919 | Hand offset ignored near centre (tremor filter) |
| `ZOOM_RATE = 26` | 948 | Hand proximity → zoom speed |
| `ROTATE_SPEED = 0.006` | 1090 | Mouse drag sensitivity |
| `ZOOM_STEP = 1.12` | 1091 | Mouse wheel zoom per notch |
| `IDLE_SPIN = false` | 1093 | Set `true` to restore the old idle auto-rotation |

---

## Screenshot

**Save Screenshot** button, or press **`S`** (ignored while typing in a field).
Saves `holohand-<ISO timestamp>.png`.

Two non-obvious requirements:
- `preserveDrawingBuffer: true` on the renderer — without it WebGL returns a **black** frame.
- The GL canvas is `alpha: true`, so it's composited onto a dark gradient before saving,
  otherwise the PNG has a transparent (looks-black) background.

Verified: 1200×700 PNG, ~800 KB, ~217k lit pixels — real content, not a blank frame.

---

## Verification hooks

Left in deliberately, harmless in normal use (defined at the end of the main script):

```js
window.__getMesh()    // current mesh object
window.__getGrid()    // {gw, gh, w, h, step}
window.__getZoom()    // state.zoom
window.__getCam()     // camera
window.__handState()  // {vel, zoomVel, fist, restZ}
window.__simHand(landmarks)  // feed synthetic landmarks through onResults
```

`__simHand` makes hand control testable without a camera. Test harnesses live beside
the app as `dbg_*.html` and drive these via headless Chrome.

---

## Backups

`backups/hollohand-code-<stamp>.tar.gz` — 19 KB, **only** `index.html` + `serve.py`.
Restores byte-identically (verified by diff). See `backups/README.md`.

Pre-change snapshots in the project root:
- `BACKUP_index_before_mouse_152921.html`
- `BACKUP_index_before_handfix_163352.html`

---

## Known state / gotchas

- **Test harnesses can lie.** Several debug probes in this project reported `FAIL` purely
  because they read `window.meshMesh` / `window.camera` across a frame boundary — those are
  always `undefined` there (they're `let` bindings in another script scope). That's why the
  `__get*` hooks exist. Trust a probe only after proving it can *see* what it claims.
- `window.scene` is **not** exposed; a probe that throws mid-`L()` silently loses every
  line after it.
- The model repo is `prs-eth/marigold-depth-v1-1`, loaded in `float16` on CUDA.
- GPU work: check `free -h` and swap before a load. An `amdgpu_job_timedout` = stop.

---

## Install

```bash
git clone <this repo> hollohand
cd hollohand
python3 -m venv .venv
./.venv/bin/pip install -r requirements.txt   # GPU path only; skip for browser fallback
```

No `requirements.txt` install is needed if you only want the in-browser fallback —
open `serve.py` (or any static server) and the page runs without Python deps.

**First run downloads `prs-eth/marigold-depth-v1-1` (~2 GB) from Hugging Face** into the
usual `~/.cache/huggingface`. It then stays resident on the GPU.

## Repo layout

```
index.html          single-file app (renderer, UI, mouse + hand controls, ONNX fallback)
serve.py            static server + POST /api/depth (Marigold on CUDA)
tests/              test harness images
archive/            pre-feature snapshots and one-off debug probes (not needed to run)
```

## License

MIT — see `LICENSE`.

