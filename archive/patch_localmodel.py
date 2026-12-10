#!/usr/bin/env python3
"""Host the depth model locally so transformers.js never touches the CDN at runtime."""
import sys
path = sys.argv[1] if len(sys.argv) > 1 else "index.html"
s = open(path).read()

old = '''            env.allowLocalModels = false;
      window.__hf = { pipeline, env };'''
new = '''            // Serve the model from our own origin — HF CDN downloads stall behind
      // Xet redirects in headless/browser contexts.
      env.allowLocalModels = true;
      env.allowRemoteModels = false;
      env.localModelPath = '';
      env.backends.onnx.wasm.wasmPaths = 'https://cdn.jsdelivr.net/npm/@huggingface/transformers@3.0.2/dist/';
      window.__hf = { pipeline, env };'''
assert old in s, "head block not found"
s = s.replace(old, new)

s = s.replace("'onnx-community/depth-anything-v2-small', {\n                dtype: 'fp16',",
              "'depthmodel', {\n                dtype: 'fp16',")
s = s.replace("""            depthPipe = await pipeline('depth-estimation', 'onnx-community/depth-anything-v2-small', {""",
              """            depthPipe = await pipeline('depth-estimation', 'depthmodel', {""")
open(path, 'w').write(s)
print('patched')
