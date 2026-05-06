// Roda backend FastAPI + frontend Next.js em paralelo, com prefixo colorido.
// Cross-platform (Windows/Linux/macOS). Sem dependência externa.
//
// Uso: npm run dev

import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { platform } from 'node:os';
import { resolve } from 'node:path';

const isWin = platform() === 'win32';
const venvPython = isWin ? '.venv\\Scripts\\python.exe' : '.venv/bin/python';

if (!existsSync(resolve(process.cwd(), venvPython))) {
  console.error('\x1b[31m✗\x1b[0m venv não encontrada. Rode primeiro: npm run setup');
  process.exit(1);
}

const C = {
  reset: '\x1b[0m',
  backend: '\x1b[36m', // cyan
  frontend: '\x1b[32m', // green
  dim: '\x1b[2m',
};

function pipe(stream, prefix, color) {
  let buffer = '';
  stream.on('data', (chunk) => {
    buffer += chunk.toString();
    let idx;
    while ((idx = buffer.indexOf('\n')) >= 0) {
      const line = buffer.slice(0, idx);
      buffer = buffer.slice(idx + 1);
      if (line.length > 0) {
        process.stdout.write(`${color}[${prefix}]${C.reset} ${line}\n`);
      }
    }
  });
}

function spawnService(name, color, cmd, args) {
  console.log(`${color}[${name}]${C.reset} ${C.dim}${cmd} ${args.join(' ')}${C.reset}`);
  // No Windows, executáveis .cmd/.bat exigem shell:true. Em Unix mantemos shell:false
  // para que Ctrl+C alcance o processo filho diretamente.
  const proc = spawn(cmd, args, {
    stdio: ['ignore', 'pipe', 'pipe'],
    shell: isWin,
    env: { ...process.env, FORCE_COLOR: '1', PYTHONUNBUFFERED: '1' },
  });
  pipe(proc.stdout, name, color);
  pipe(proc.stderr, name, color);
  return proc;
}

const backend = spawnService('backend', C.backend, venvPython, [
  '-m', 'uvicorn',
  'backend.api.main:app',
  '--reload',
  '--host', '127.0.0.1',
  '--port', '8000',
]);

const frontend = spawnService('frontend', C.frontend,
  isWin ? 'npx.cmd' : 'npx',
  ['next', 'dev']
);

let shuttingDown = false;
function shutdown(signal) {
  if (shuttingDown) return;
  shuttingDown = true;
  console.log(`\n${C.dim}↓ recebido ${signal}, parando serviços...${C.reset}`);
  backend.kill('SIGTERM');
  frontend.kill('SIGTERM');
  setTimeout(() => process.exit(0), 2000);
}

process.on('SIGINT', () => shutdown('SIGINT'));
process.on('SIGTERM', () => shutdown('SIGTERM'));

backend.on('exit', (code) => {
  if (!shuttingDown) {
    console.log(`${C.backend}[backend]${C.reset} encerrou (code ${code}); parando frontend...`);
    frontend.kill('SIGTERM');
    process.exit(code ?? 1);
  }
});

frontend.on('exit', (code) => {
  if (!shuttingDown) {
    console.log(`${C.frontend}[frontend]${C.reset} encerrou (code ${code}); parando backend...`);
    backend.kill('SIGTERM');
    process.exit(code ?? 1);
  }
});

console.log(`${C.dim}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${C.reset}`);
console.log(`${C.dim}Backend:  http://localhost:8000   (Swagger: /docs)${C.reset}`);
console.log(`${C.dim}Frontend: http://localhost:3000${C.reset}`);
console.log(`${C.dim}Ctrl+C para parar ambos.${C.reset}`);
console.log(`${C.dim}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${C.reset}`);
