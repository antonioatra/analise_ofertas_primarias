import path from "node:path";
import { fileURLToPath } from "node:url";
import type { NextConfig } from "next";

// Resolve diretório do arquivo (compatível com ESM e CJS)
const here =
  typeof __dirname !== "undefined"
    ? __dirname
    : path.dirname(fileURLToPath(import.meta.url));

const nextConfig: NextConfig = {
  // Fixa o root do workspace pra evitar inferência incorreta quando
  // existem outros lockfiles em diretórios pais (ex: ~/package-lock.json).
  turbopack: {
    root: here,
  },
};

export default nextConfig;
