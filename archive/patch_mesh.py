#!/usr/bin/env python3
"""Patch index.html: replace point-cloud renderer with displaced textured mesh."""
import sys, re

path = sys.argv[1] if len(sys.argv) > 1 else "index.html"
s = open(path).read()

# --- 1. Replace createPointCloud with createMesh (keep the old name as alias) ---
start = s.index("        function createPointCloud(colorData, depthData, w, h) {")
end = s.index("        // Initialize with default wave", start)

new_fn = '''        let meshMesh = null;
        let depthBuf = null;   // Int16Array of depths 0-255
        let colorBuf = null;   // Uint8Array RGB
        let bufW = 0, bufH = 0;

        function createPointCloud(colorData, depthData, w, h) {
            // Kept as the entry point name so listeners and upload handlers still work.
            depthBuf = depthData; colorBuf = colorData; bufW = w; bufH = h;
            buildMesh();
        }

        function buildMesh() {
            if (!depthBuf) return;
            if (meshMesh) { scene.remove(meshMesh); meshMesh.geometry.dispose(); meshMesh.material.dispose(); }

            const w = bufW, h = bufH;
            const depthScale = parseFloat(document.getElementById('depth-scale').value) / 2;

            // Plane grid at 60% downsample from the depth buffer to keep triangle count sane.
            const step = Math.max(1, Math.floor(w / 320));
            const gw = Math.floor((w - 1) / step) + 1;
            const gh = Math.floor((h - 1) / step) + 1;
            const numVerts = gw * gh;

            const positions = new Float32Array(numVerts * 3);
            const colors    = new Float32Array(numVerts * 3);
            const uvs       = new Float32Array(numVerts * 2);

            for (let gy = 0; gy < gh; gy++) {
                for (let gx = 0; gx < gw; gx++) {
                    const v = gy * gw + gx;
                    const px = Math.min(w - 1, gx * step);
                    const py = Math.min(h - 1, gy * step);
                    const si = py * w + px;

                    const zn = depthBuf[si] / 255;
                    positions[3*v]   = (px - w / 2) * 0.1;
                    positions[3*v+1] = -(py - h / 2) * 0.1;
                    positions[3*v+2] = zn * depthScale;

                    colors[3*v]   = colorBuf[3*si]   / 255;
                    colors[3*v+1] = colorBuf[3*si+1] / 255;
                    colors[3*v+2] = colorBuf[3*si+2] / 255;

                    uvs[2*v]   = px / (w - 1);
                    uvs[2*v+1] = 1 - (py / (h - 1));
                }
            }

            const indices = [];
            for (let gy = 0; gy < gh - 1; gy++) {
                for (let gx = 0; gx < gw - 1; gx++) {
                    const a = gy * gw + gx;
                    const b = a + 1;
                    const c = a + gw;
                    const d = c + 1;
                    indices.push(a, c, b,  b, c, d);
                }
            }

            const geometry = new THREE.BufferGeometry();
            geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
            geometry.setAttribute('color', new THREE.BufferAttribute(colors, 3));
            geometry.setAttribute('uv', new THREE.BufferAttribute(uvs, 2));
            geometry.setIndex(indices);
            geometry.computeVertexNormals();
            geometry.computeBoundingSphere();

            const material = new THREE.MeshBasicMaterial({
                vertexColors: true,
                side: THREE.DoubleSide,
                wireframe: document.getElementById('wireframe-toggle')?.checked || false
            });

            meshMesh = new THREE.Mesh(geometry, material);
            pointsMesh = meshMesh;   // alias so existing camera/rotation code drives it
            scene.add(meshMesh);
        }

'''
s = s[:start] + new_fn + s[end:]

# --- 2. Slider listeners: point-size no longer applies; depth-scale rebuilds ---
s = s.replace(
"""        document.getElementById('point-size').addEventListener('input', (e) => {
            if(pointsMesh) pointsMesh.material.size = parseFloat(e.target.value);
        });""",
"""        document.getElementById('point-size').addEventListener('input', (e) => {
            // point size is meaningless on a mesh; no-op (slider kept for layout)
        });""")

s = s.replace(
"""            if(currentImg || currentDepth) updateSceneFromImages();
            else {
                // Regenerate default
                const d = generateDefaultTextures();
                createPointCloud(d.color, d.depth, d.width, d.height);
            }""",
"""            buildMesh();""")

# --- 3. Higher process resolution ---
s = s.replace("processCanvas.width = 300; // Downscale for performance",
              "processCanvas.width = 640; // Downscale for performance")
s = s.replace("let w = 300, h = 300;", "let w = 640, h = 640;")

open(path, 'w').write(s)
print(f"patched {path}")
