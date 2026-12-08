import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import esbuild from 'esbuild';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, '..');
const distDir = path.join(rootDir, 'dist');
fs.mkdirSync(distDir, { recursive: true });

const result = await esbuild.build({
  entryPoints: [path.join(__dirname, 'src', 'app.js')],
  bundle: true,
  minify: true,
  format: 'iife',
  target: ['es2022'],
  write: false,
});

const jsCode = result.outputFiles[0].text;
const cssCode = fs.readFileSync(path.join(__dirname, 'src', 'style.css'), 'utf8');

const html = `<!DOCTYPE html>
<html lang="zh-CN" data-theme="dark">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>zywoo工作节点</title>
  <style>${cssCode}</style>
</head>
<body>
  <div id="appRoot"></div>
  <div id="zywooTip" class="float-tip" role="tooltip"></div>
  <div class="toast-wrap" id="toastWrap" aria-live="polite"></div>
  <input type="file" id="hiddenFilePicker" multiple style="display:none" />
  <script>${jsCode}</script>
</body>
</html>
`;

const outPath = path.join(distDir, 'app.html');
fs.writeFileSync(outPath, html, 'utf8');
console.log(`Built ${outPath} (${Buffer.byteLength(html, 'utf8')} bytes)`);
