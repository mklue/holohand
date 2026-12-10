#!/usr/bin/env python3
"""Add in-browser depth generation (transformers.js, Depth Anything V2 Small)."""
import sys
path = sys.argv[1] if len(sys.argv) > 1 else "index.html"
s = open(path).read()

# 1. Add transformers.js to head
s = s.replace(
    '    <!-- Three.js -->',
    '''    <!-- Transformers.js (in-browser depth estimation) -->
    <script type="module">
      import { pipeline, env } from 'https://cdn.jsdelivr.net/npm/@huggingface/transformers@3.0.2';
      env.allowLocalModels = false;
      window.__hf = { pipeline, env };
    </script>

    <!-- Three.js -->''')

# 2. Replace the two upload cards with: one Photo button + progress + Depth button
old_cards = '''                <div class="grid grid-cols-2 gap-2">
                    <label class="cursor-pointer bg-gray-800 hover:bg-gray-700 border border-gray-700 rounded-lg p-3 text-center transition-colors">
                        <i data-lucide="image" class="w-5 h-5 mx-auto mb-1 text-blue-400"></i>
                        <span class="text-[10px] text-gray-300 block">Color Map</span>
                        <input type="file" id="upload-color" accept="image/*" class="hidden">
                    </label>
                    <label class="cursor-pointer bg-gray-800 hover:bg-gray-700 border border-gray-700 rounded-lg p-3 text-center transition-colors">
                        <i data-lucide="layers" class="w-5 h-5 mx-auto mb-1 text-purple-400"></i>
                        <span class="text-[10px] text-gray-300 block">Depth Map</span>
                        <input type="file" id="upload-depth" accept="image/*" class="hidden">
                    </label>
                </div>'''
new_cards = '''                <label class="cursor-pointer bg-blue-700 hover:bg-blue-600 border border-blue-500 rounded-lg p-3 text-center transition-colors block">
                    <i data-lucide="sparkles" class="w-5 h-5 mx-auto mb-1 text-white"></i>
                    <span class="text-[10px] text-white font-medium block">Photo &rarr; 3D (auto depth)</span>
                    <input type="file" id="upload-photo" accept="image/*" class="hidden">
                </label>
                <div id="depth-progress" class="hidden">
                    <div class="flex justify-between text-[10px] text-gray-400 mb-1"><span id="depth-stage">Loading model…</span><span id="depth-pct"></span></div>
                    <div class="w-full h-1 bg-gray-800 rounded"><div id="depth-bar" class="h-1 bg-blue-500 rounded transition-all" style="width:0%"></div></div>
                </div>
                <div class="grid grid-cols-2 gap-2">
                    <label class="cursor-pointer bg-gray-800 hover:bg-gray-700 border border-gray-700 rounded-lg p-2 text-center transition-colors">
                        <i data-lucide="image" class="w-4 h-4 mx-auto mb-1 text-blue-400"></i>
                        <span class="text-[10px] text-gray-300 block">Color only</span>
                        <input type="file" id="upload-color" accept="image/*" class="hidden">
                    </label>
                    <label class="cursor-pointer bg-gray-800 hover:bg-gray-700 border border-gray-700 rounded-lg p-2 text-center transition-colors">
                        <i data-lucide="layers" class="w-4 h-4 mx-auto mb-1 text-purple-400"></i>
                        <span class="text-[10px] text-gray-300 block">Depth only</span>
                        <input type="file" id="upload-depth" accept="image/*" class="hidden">
                    </label>
                </div>'''
assert old_cards in s
s = s.replace(old_cards, new_cards)

# 3. Insert the depth-generation code before the Controls Listeners block
anchor = "        // --- Controls Listeners ---"
depth_code = '''        // --- In-Browser Depth Estimation (Depth Anything V2 Small via transformers.js) ---
        let depthPipe = null;

        async function getDepthPipeline(onProgress) {
            if (depthPipe) return depthPipe;
            for (let i = 0; i < 200 && !window.__hf; i++) await new Promise(r => setTimeout(r, 50));
            if (!window.__hf) throw new Error('transformers.js failed to load (CDN blocked?)');
            const { pipeline } = window.__hf;
            const stageEl = document.getElementById('depth-stage');
            if (stageEl) stageEl.textContent = 'Downloading model (~25 MB, first time only)…';
            depthPipe = await pipeline('depth-estimation', 'onnx-community/depth-anything-v2-small', {
                dtype: 'fp16',
                progress_callback: (p) => {
                    if (p.status === 'progress' && p.total) {
                        const pct = Math.round(p.loaded / p.total * 100);
                        const bar = document.getElementById('depth-bar');
                        const pctEl = document.getElementById('depth-pct');
                        if (bar) bar.style.width = pct + '%';
                        if (pctEl && p.file) pctEl.textContent = p.file.split('/').pop() + ' ' + pct + '%';
                        if (stageEl) stageEl.textContent = 'Downloading model…';
                    }
                }
            });
            return depthPipe;
        }

        async function photoToDepthAndRender(imgEl) {
            const wrap = document.getElementById('depth-progress');
            const stageEl = document.getElementById('depth-stage');
            const bar = document.getElementById('depth-bar');
            const pctEl = document.getElementById('depth-pct');
            if (wrap) wrap.classList.remove('hidden');
            if (bar) bar.style.width = '0%';
            if (pctEl) pctEl.textContent = '';
            try {
                const pipe = await getDepthPipeline();
                if (stageEl) stageEl.textContent = 'Estimating depth…';

                const out = await pipe(imgEl);
                const depthCanvas = out.depth;
                // Resize depth canvas to the working resolution
                const W = 640, H = Math.max(1, Math.round(imgEl.height / imgEl.width * W));
                const tmp = document.createElement('canvas');
                tmp.width = W; tmp.height = H;
                tmp.getContext('2d').drawImage(depthCanvas, 0, 0, W, H);

                // Colour buffer from the photo
                const cc = document.createElement('canvas');
                cc.width = W; cc.height = H;
                cc.getContext('2d').drawImage(imgEl, 0, 0, W, H);
                const cdata = cc.getContext('2d').getImageData(0, 0, W, H).data;
                const colorArr = new Uint8Array(W * H * 3);
                for (let i = 0; i < W * H; i++) {
                    colorArr[3*i] = cdata[4*i];
                    colorArr[3*i+1] = cdata[4*i+1];
                    colorArr[3*i+2] = cdata[4*i+2];
                }

                const ddata = tmp.getContext('2d').getImageData(0, 0, W, H).data;
                const depthArr = new Uint8Array(W * H);
                for (let i = 0; i < W * H; i++) depthArr[i] = ddata[4*i];

                currentImg = imgEl; // keep colour source
                createPointCloud(colorArr, depthArr, W, H);

                if (stageEl) stageEl.textContent = 'Done';
                const b = document.getElementById('status-badge');
                if (b) b.innerHTML = '<div class="w-2 h-2 rounded-full bg-green-500"></div> Depth Generated';
                setTimeout(() => wrap && wrap.classList.add('hidden'), 1200);
            } catch (err) {
                console.error('depth generation failed', err);
                if (stageEl) stageEl.textContent = 'Failed: ' + (err.message || err);
                if (bar) bar.style.background = '#dc2626';
            }
        }

        document.getElementById('upload-photo').addEventListener('change', (e) => {
            const file = e.target.files[0];
            if (!file) return;
            const img = new Image();
            img.onload = () => photoToDepthAndRender(img);
            img.src = URL.createObjectURL(file);
        });

''' + anchor
assert anchor in s
s = s.replace(anchor, depth_code, 1)

open(path, 'w').write(s)
print("patched", path)
