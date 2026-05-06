// Setup one-shot — cria venv, instala deps Python e Node, copia .env templates.
// Idempotente: pode rodar várias vezes; pula etapas já feitas.
//
// Uso: npm run setup

import { spawnSync } from 'node:child_process';
import { copyFileSync, existsSync, mkdirSync } from 'node:fs';
import { platform } from 'node:os';
import { resolve } from 'node:path';

const isWin = platform() === 'win32';
const root = resolve(process.cwd());
const venvDir = resolve(root, '.venv');
const venvPython = isWin
  ? resolve(venvDir, 'Scripts', 'python.exe')
  : resolve(venvDir, 'bin', 'python');

const C = {
  cyan: '\x1b[36m',
  green: '\x1b[32m',
  yellow: '\x1b[33m',
  red: '\x1b[31m',
  dim: '\x1b[2m',
  reset: '\x1b[0m',
};

const log = (msg) => console.log(`${C.cyan}▶${C.reset} ${msg}`);
const ok = (msg) => console.log(`${C.green}✓${C.reset} ${msg}`);
const skip = (msg) => console.log(`${C.dim}○ ${msg}${C.reset}`);
const fail = (msg) => {
  console.error(`${C.red}✗${C.reset} ${msg}`);
  process.exit(1);
};

function run(cmd, args, opts = {}) {
  const result = spawnSync(cmd, args, { stdio: 'inherit', shell: false, ...opts });
  if (result.error) fail(`Falhou: ${cmd} ${args.join(' ')} — ${result.error.message}`);
  if (result.status !== 0) fail(`${cmd} saiu com código ${result.status}`);
}

// ============================================================
// 1. Criar venv
// ============================================================
log('Verificando venv...');
if (existsSync(venvPython)) {
  skip(`venv já existe em ${venvDir}`);
} else {
  log('Criando venv com Python 3...');
  const py = isWin ? 'python' : 'python3';
  run(py, ['-m', 'venv', venvDir]);
  ok('venv criada');
}

// ============================================================
// 2. Atualizar pip + instalar requirements
// ============================================================
log('Atualizando pip...');
run(venvPython, ['-m', 'pip', 'install', '--upgrade', '--quiet', 'pip']);
ok('pip atualizado');

log('Instalando dependências Python (pode demorar)...');
run(venvPython, ['-m', 'pip', 'install', '-r', 'backend/requirements.txt']);
ok('Python deps instaladas');

// ============================================================
// 3. Instalar deps Node
// ============================================================
log('Verificando node_modules...');
if (existsSync(resolve(root, 'node_modules'))) {
  skip('node_modules já existe (rode `npm install` se quiser atualizar)');
} else {
  log('Rodando npm install...');
  const npm = isWin ? 'npm.cmd' : 'npm';
  run(npm, ['install']);
  ok('Node deps instaladas');
}

// ============================================================
// 4. Copiar templates de env
// ============================================================
const envFiles = [
  { src: 'backend/.env.example', dst: 'backend/.env' },
  { src: '.env.local.example', dst: '.env.local' },
];

for (const { src, dst } of envFiles) {
  if (existsSync(resolve(root, dst))) {
    skip(`${dst} já existe`);
  } else if (existsSync(resolve(root, src))) {
    copyFileSync(resolve(root, src), resolve(root, dst));
    ok(`${dst} criado a partir de ${src}`);
  } else {
    console.log(`${C.yellow}!${C.reset} Template ${src} não encontrado — pulando ${dst}`);
  }
}

// ============================================================
// Final
// ============================================================
console.log();
console.log(`${C.green}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${C.reset}`);
console.log(`${C.green}✅ Setup completo${C.reset}`);
console.log();
console.log(`Próximos passos:`);
console.log(`  ${C.cyan}npm run dev${C.reset}            # backend + frontend juntos`);
console.log(`  ${C.cyan}npm run dev:frontend${C.reset}   # só Next.js (porta 3000)`);
console.log(`  ${C.cyan}npm run dev:backend${C.reset}    # só FastAPI (porta 8000)`);
console.log();
console.log(`Opcional para LLM real no co-piloto:`);
console.log(`  ${C.dim}ollama pull qwen2.5-coder:7b${C.reset}`);
console.log(`  ${C.dim}ollama serve${C.reset}`);
console.log(`${C.green}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${C.reset}`);
