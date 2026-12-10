#!/usr/bin/env python3
"""Replace transformers.js pipeline with a direct ONNX Runtime Web pipeline.

Why: transformers.js 3.0.2 in a browser hangs on local model loading and its
wasmPaths must be same-origin relative. Calling ort-web directly is smaller,
faster and fully under our control.
"""
import sys, re
path = sys.argv[1] if len(sys.argv) > 1 else "index.html"
s = open(path).read()

# --- 1. drop the transformers.js module script ---
s = re.sub(r'    <!-- Transformers\.js \(in-browser depth estimation\) -->\s*'
           r'<script type="module">.*?</script>\s*', '', s, flags=re.S)

# --- 2. replace the whole in-browser depth block ---
start = s.index("        // --- In-Browser Depth Estimation")
end = s.index("        // --- Controls Listeners ---")

new_block = r'''        // --- In-Browser Depth Estimation (Depth Anything V2 Small, ONNX Runtime Web / WASM) ---
        const DEPTH_MODEL = 'depthmodel/onnx/model_fp16.onnx';
        const DEPTH_SIZE = 518;          // the model's fixed input resolution
        const DEPTH_MEAN = [0.485, 0.456, 0.406];
        const DEPTH_STD  = [0.229, 0.224, 0.225];
        let ortRuntime = null, depthSession = null;

        function setDepthUI(show, stage, pct, failed) {
            const wrap = document.getElementById('depth-progress');
            const stageEl = document.getElementById('depth-stage');
            const bar = document.getElementById('depth-bar');
            const pctEl = document.getElementById('depth-pct');
            if (wrap) wrap.classList.toggle('hidden', !show);
            if (stage && stageEl) stageEl.textContent = stage;
            if (pct != null && bar) bar.style.width = pct + '%';
            if (pct != null && pctEl) pctEl.textContent = pct ? pct + '%' : '';
            if (bar) bar.style.background = failed ? '#dc2626' : '#3b82f6';
        }

        async function getDepthSession() {
            if (depthSession) return depthSession;
            setDepthUI(true, 'Loading ONNX runtime…', 5);
            if (!ortRuntime) {
                const mod = await import('https://cdn.jsdelivr.net/npm/onnxruntime-web@1.19.2/dist/ort.wasm.min.mjs');
                ortRuntime = mod.default || mod;
            }
            ortRuntime.env.wasm.numThreads = 1;              // single-thread: no COOP/COEP headers needed
            ortRuntime.env.wasm.wasmPaths = location.origin + '/ort/';   // MUST be relative to origin
            setDepthUI(true, 'Downloading depth model (27 MB, cached after first run)…', 15);
            depthSession = await ortRuntime.InferenceSession.create(DEPTH_MODEL, { executionProviders: ['wasm'] });
            setDepthUI(true, 'Model ready', 40);
            return depthSession;
        }

        function loadImageFromFile(file) {
            return new Promise((resolve, reject) => {
                const img = new Image();
                img.onload = () => resolve(img);
                img.onerror = () => reject(new Error('could not decode image'));
                img.src = URL.createObjectURL(file);
            });
        }

        async function estimateDepth(imgEl) {
            const ort = ortRuntime || (await getDepthSession(), ortRuntime);
            const S = DEPTH_SIZE;

            // Letterbox into the model's square input, then normalise with ImageNet stats.
            const cv = document.createElement('canvas');
            cv.width = S; cv.height = S;
            const g = cv.getContext('2d', { willReadFrequently: true });
            g.fillStyle = '#000'; g.fillRect(0, 0, S, S);
            const r = Math.min(S / imgEl.width, S / imgEl.height);
            const dw = imgEl.width * r, dh = imgEl.height * r;
            g.drawImage(imgEl, (S - dw) / 2, (S - dh) / 2, dw, dh);
            const px = g.getImageData(0, 0, S, S).data;

            const data = new Float32Array(3 * S * S);
            for (let i = 0; i < S * S; i++) {
                for (let ch = 0; ch < 3; ch++) {
                    data[ch * S * S + i] = (px[i * 4 + ch] / 255 - DEPTH_MEAN[ch]) / DEPTH_STD[ch];
                }
            }

            setDepthUI(true, 'Estimating depth…', 60);
            const out = await depthSession.run({ pixel_values: new ort.Tensor('float32', data, [1, 3, S, S]) });
            const key = Object.keys(out)[0];
            const dims = out[key].dims;
            const H = dims[dims.length - 2], W = dims[dims.length - 1];
            const d = out[key].data;

            let mn = Infinity, mx = -Infinity;
            for (let i = 0; i < W * H; i++) { const v = d[i]; if (v < mn) mn = v; if (v > mx) mx = v; }

            // Depth Anything emits inverse depth (large = near). The renderer treats
            // bright as far, so invert and normalise to 0-255.
            const depthArr = new Uint8Array(W * H);
            const span = (mx - mn) || 1;
            for (let i = 0; i < W * H; i++) {
                depthArr[i] = Math.round(Math.max(0, Math.min(1, 1 - (d[i] - mn) / span)) * 255);
            }
            return { depth: depthArr, width: W, height: H };
        }

        async function photoToDepthAndRender(imgEl) {
            try {
                setDepthUI(true, 'Starting…', 2);
                await getDepthSession();
                const { depth, width, height } = await estimateDepth(imgEl);

                setDepthUI(true, 'Building mesh…', 85);
                const W = 640, H = Math.max(1, Math.round(imgEl.height / imgEl.width * W));
                const cc = document.createElement('canvas');
                cc.width = W; cc.height = H;
                cc.getContext('2d').drawImage(imgEl, 0, 0, W, H);
                const cd = cc.getContext('2d').getImageData(0, 0, W, H).data;
                const colorArr = new Uint8Array(W * H * 3);
                for (let i = 0; i < W * H; i++) {
                    colorArr[3 * i] = cd[4 * i];
                    colorArr[3 * i + 1] = cd[4 * i + 1];
                    colorArr[3 * i + 2] = cd[4 * i + 2];
                }

                // Resample the square depth output to the colour aspect / resolution.
                const dz = document.createElement('canvas');
                dz.width = width; dz.height = height;
                const zg = dz.getContext('2d');
                const zid = zg.createImageData(width, height);
                for (let i = 0; i < width * height; i++) {
                    zid.data[4 * i] = zid.data[4 * i + 1] = zid.data[4 * i + 2] = depth[i];
                    zid.data[4 * i + 3] = 255;
                }
                zg.putImageData(zid, 0, 0);

                const sc = document.createElement('canvas');
                sc.width = W; sc.height = H;
                // Re-letterbox the depth the same way the photo was letterboxed,
                // so the two align.
                const sctx = sc.getContext('2d');
                sctx.fillStyle = '#808080'; sctx.fillRect(0, 0, W, H);
                const rr = Math.min(W / width, H / height);
                const sw = width * rr, sh = height * rr;
                sctx.drawImage(dz, (W - sw) / 2, (H - sh) / 2, sw, sh);
                const sd = sctx.getImageData(0, 0, W, H).data;
                const depthArr = new Uint8Array(W * H);
                for (let i = 0; i < W * H; i++) depthArr[i] = sd[4 * i];

                currentImg = imgEl;
                createPointCloud(colorArr, depthArr, W, H);

                setDepthUI(true, 'Done', 100);
                const b = document.getElementById('status-badge');
                if (b) b.innerHTML = '<div class="w-2 h-2 rounded-full bg-green-500"></div> Depth Generated';
                setTimeout(() => setDepthUI(false), 1400);
            } catch (err) {
                console.error('depth generation failed', err);
                setDepthUI(true, 'Failed: ' + (err.message || err), 100, true);
            }
        }

        document.getElementById('upload-photo').addEventListener('change', async (e) => {
            const file = e.target.files[0];
            if (!file) return;
            try {
                const img = await loadImageFromFile(file);
                await photoToDepthAndRender(img);
            } catch (err) {
                setDepthUI(true, 'Failed: ' + (err.message || err), 100, true);
            }
        });

'''
s = s[:start] + new_block + s[end:]

open(path, 'w').write(s)
print("patched", path)
