// Roda Ollama (opcional) + backend FastAPI + frontend Next.js em paralelo, com prefixo colorido.
// Cross-platform (Windows/Linux/macOS). Sem dependência externa.
//
// Uso: npm run dev

import { spawn, spawnSync } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import { createConnection } from 'node:net';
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
  ollama: '\x1b[35m', // magenta
  backend: '\x1b[36m', // cyan
  frontend: '\x1b[32m', // green
  warn: '\x1b[33m', // yellow
  err: '\x1b[31m',
  dim: '\x1b[2m',
};

// ============================================================
// Carrega .env.local e injeta no env de todos os spawns.
// ============================================================
function carregarEnvLocal() {
  const envPath = resolve(process.cwd(), '.env.local');
  if (!existsSync(envPath)) return {};
  const conteudo = readFileSync(envPath, 'utf-8');
  const env = {};
  for (const linha of conteudo.split(/\r?\n/)) {
    const trimmed = linha.trim();
    if (!trimmed || trimmed.startsWith('#')) continue;
    const igual = trimmed.indexOf('=');
    if (igual === -1) continue;
    const chave = trimmed.slice(0, igual).trim();
    let valor = trimmed.slice(igual + 1).trim();
    // remove aspas envolventes
    if ((valor.startsWith('"') && valor.endsWith('"')) ||
        (valor.startsWith("'") && valor.endsWith("'"))) {
      valor = valor.slice(1, -1);
    }
    env[chave] = valor;
  }
  return env;
}

const envLocal = carregarEnvLocal();
const baseEnv = {
  ...process.env,
  ...envLocal,
  FORCE_COLOR: '1',
  PYTHONUNBUFFERED: '1',
};

// ============================================================
// Helpers
// ============================================================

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
  const proc = spawn(cmd, args, {
    stdio: ['ignore', 'pipe', 'pipe'],
    shell: isWin,
    env: baseEnv,
  });
  pipe(proc.stdout, name, color);
  pipe(proc.stderr, name, color);
  return proc;
}

function comandoExiste(cmd) {
  const probe = isWin ? 'where' : 'which';
  const r = spawnSync(probe, [cmd], { shell: isWin, encoding: 'utf-8' });
  return r.status === 0 && r.stdout.trim().length > 0;
}

/**
 * Encontra o binário do Ollama mesmo quando não está no PATH (caso comum no
 * Windows logo após instalar — PATH só atualiza em terminais novos).
 * Devolve o caminho absoluto, ou null se não encontrar.
 */
function acharOllama() {
  const r = spawnSync(isWin ? 'where' : 'which', ['ollama'], {
    shell: isWin, encoding: 'utf-8',
  });
  if (r.status === 0) {
    const linha = r.stdout.split(/\r?\n/).find((l) => l.trim().length > 0);
    if (linha) return linha.trim();
  }

  // Paths comuns por plataforma
  const home = process.env.USERPROFILE || process.env.HOME || '';
  const candidatos = isWin
    ? [
        `${process.env.LOCALAPPDATA || ''}\\Programs\\Ollama\\ollama.exe`,
        `${home}\\AppData\\Local\\Programs\\Ollama\\ollama.exe`,
        'C:\\Program Files\\Ollama\\ollama.exe',
      ]
    : [
        '/usr/local/bin/ollama',
        '/usr/bin/ollama',
        '/opt/homebrew/bin/ollama',
        `${home}/.local/bin/ollama`,
      ];

  for (const path of candidatos) {
    if (path && existsSync(path)) return path;
  }
  return null;
}

async function listarModelosOllama() {
  try {
    const res = await fetch('http://127.0.0.1:11434/api/tags');
    if (!res.ok) return [];
    const data = await res.json();
    return (data.models || []).map((m) => m.name);
  } catch {
    return [];
  }
}

function portaEmUso(porta, host = '127.0.0.1') {
  return new Promise((resolveCheck) => {
    const sock = createConnection({ port: porta, host, timeout: 500 }, () => {
      sock.destroy();
      resolveCheck(true);
    });
    sock.on('error', () => resolveCheck(false));
    sock.on('timeout', () => {
      sock.destroy();
      resolveCheck(false);
    });
  });
}

// ============================================================
// Spawn dos serviços
// ============================================================

async function main() {
  const services = [];

  // 1. Ollama — tenta iniciar se instalado e ainda não estiver rodando
  const ollamaPorta = 11434;
  const ollamaJaRodando = await portaEmUso(ollamaPorta);
  const ollamaBin = ollamaJaRodando ? null : acharOllama();

  if (ollamaJaRodando) {
    const modelos = await listarModelosOllama();
    console.log(`${C.ollama}[ollama]${C.reset} ${C.dim}já está rodando em :${ollamaPorta} — reutilizando${C.reset}`);
    if (modelos.length === 0) {
      console.log(`${C.warn}[ollama] nenhum modelo baixado.${C.reset} Síntese cairá no fallback determinístico.`);
      console.log(`${C.dim}   Baixe um modelo: ollama pull qwen2.5-coder:7b   (4.7GB)${C.reset}`);
      console.log(`${C.dim}   Ou opção mais leve: ollama pull qwen2.5:3b      (1.9GB)${C.reset}`);
    } else {
      console.log(`${C.dim}[ollama] modelos disponíveis: ${modelos.join(', ')}${C.reset}`);
    }
  } else if (ollamaBin) {
    console.log(`${C.ollama}[ollama]${C.reset} ${C.dim}encontrado em ${ollamaBin}${C.reset}`);
    const ollama = spawnService('ollama', C.ollama, ollamaBin, ['serve']);
    services.push({ name: 'ollama', proc: ollama, fatal: false });
  } else {
    console.log(`${C.warn}[ollama] não instalado.${C.reset} Síntese LLM rodará em modo determinístico.`);
    console.log(`${C.dim}   Para instalar: https://ollama.com/download${C.reset}`);
    console.log(`${C.dim}   Após instalar, baixe o modelo: ollama pull qwen2.5-coder:7b${C.reset}`);
  }

  // 2. Backend FastAPI
  const backend = spawnService('backend', C.backend, venvPython, [
    '-m', 'uvicorn',
    'backend.api.main:app',
    '--reload',
    '--host', '127.0.0.1',
    '--port', '8000',
  ]);
  services.push({ name: 'backend', proc: backend, fatal: true });

  // 3. Frontend Next.js
  const frontend = spawnService(
    'frontend',
    C.frontend,
    isWin ? 'npx.cmd' : 'npx',
    ['next', 'dev'],
  );
  services.push({ name: 'frontend', proc: frontend, fatal: true });

  // ============================================================
  // Shutdown coordenado
  // ============================================================

  let shuttingDown = false;
  function shutdown(signal) {
    if (shuttingDown) return;
    shuttingDown = true;
    console.log(`\n${C.dim}↓ recebido ${signal}, parando serviços...${C.reset}`);
    for (const { proc } of services) {
      proc.kill('SIGTERM');
    }
    setTimeout(() => process.exit(0), 2000);
  }

  process.on('SIGINT', () => shutdown('SIGINT'));
  process.on('SIGTERM', () => shutdown('SIGTERM'));

  for (const { name, proc, fatal } of services) {
    proc.on('exit', (code) => {
      if (shuttingDown) return;
      if (fatal) {
        console.log(`${C.err}[${name}]${C.reset} encerrou (code ${code}); parando os demais...`);
        for (const { proc: outro } of services) {
          if (outro !== proc) outro.kill('SIGTERM');
        }
        process.exit(code ?? 1);
      } else {
        console.log(`${C.warn}[${name}]${C.reset} encerrou (code ${code}); seguindo sem ele.`);
      }
    });
  }

  // ============================================================
  // Banner
  // ============================================================
  console.log(`${C.dim}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${C.reset}`);
  if (ollamaJaRodando || ollamaBin) {
    console.log(`${C.dim}Ollama:   http://localhost:11434${C.reset}`);
  }
  console.log(`${C.dim}Backend:  http://localhost:8000   (Swagger: /docs)${C.reset}`);
  console.log(`${C.dim}Frontend: http://localhost:3000${C.reset}`);
  if (envLocal.BRAPI_TOKEN) {
    console.log(`${C.dim}BRAPI:    token detectado em .env.local${C.reset}`);
  } else {
    console.log(`${C.warn}BRAPI:    sem token — cotações reais limitadas (registre em https://brapi.dev)${C.reset}`);
  }
  console.log(`${C.dim}Ctrl+C para parar todos.${C.reset}`);
  console.log(`${C.dim}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${C.reset}`);
}

main().catch((err) => {
  console.error(`${C.err}[dev]${C.reset} erro fatal:`, err);
  process.exit(1);
});
