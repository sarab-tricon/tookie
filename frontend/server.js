import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const publicDir = path.join(here, 'public');
const srcDir = path.join(here, 'src');
const PORT = Number(process.env.PORT) || 4410;

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.png': 'image/png',
  '.svg': 'image/svg+xml',
};

function sendFile(res, filePath) {
  const ext = path.extname(filePath).toLowerCase();
  res.writeHead(200, {
    'Content-Type': MIME[ext] || 'application/octet-stream',
    'Cache-Control': 'no-store',
  });
  fs.createReadStream(filePath).pipe(res);
}

const server = http.createServer((req, res) => {
  const url = new URL(req.url, 'http://localhost');
  const pathname = decodeURIComponent(url.pathname);

  if (pathname.startsWith('/src/')) {
    const target = path.resolve(srcDir, pathname.slice('/src/'.length));
    if (target.startsWith(srcDir + path.sep) && fs.existsSync(target) && fs.statSync(target).isFile()) {
      return sendFile(res, target);
    }
    res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });
    return res.end('Not found');
  }

  const relPublic = pathname.replace(/^\/+/, '').replace(/^public\//, '');
  const publicTarget = path.resolve(publicDir, relPublic);
  if (pathname !== '/' && publicTarget.startsWith(publicDir + path.sep) && fs.existsSync(publicTarget) && fs.statSync(publicTarget).isFile()) {
    return sendFile(res, publicTarget);
  }

  return sendFile(res, path.join(publicDir, 'index.html'));
});

server.on('error', (err) => {
  if (err.code === 'EADDRINUSE') {
    console.error(`Port ${PORT} is already in use. Set PORT to another value or stop the existing process.`);
    process.exit(1);
  }
  throw err;
});

server.listen(PORT, () => {
  console.log(`Tookie frontend running at http://localhost:${PORT}`);
});
