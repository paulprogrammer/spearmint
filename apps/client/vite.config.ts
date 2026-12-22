import path from "path";
import fs from "fs";
import { defineConfig, transformWithEsbuild, Plugin } from "vite";
import react from "@vitejs/plugin-react";

const pkg = JSON.parse(
  fs.readFileSync(path.resolve(__dirname, "package.json"), "utf8")
);

function jsAsJsxPlugin(): Plugin {
  return {
    name: "treat-js-files-as-jsx",
    enforce: "pre",
    async transform(code, id) {
      if (!id.match(/\.js$/) || id.includes("node_modules")) {
        return null;
      }
      return transformWithEsbuild(code, id, {
        loader: "jsx",
        jsx: "automatic",
      });
    },
  };
}

export default defineConfig(({ mode }) => ({
  plugins: [jsAsJsxPlugin(), react()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./@"),
      "~lib": path.resolve(__dirname, "./lib"),
    },
  },
  define: {
    "process.env.NODE_ENV": JSON.stringify(
      mode === "production" ? "production" : "development"
    ),
    "process.env.NEXT_PUBLIC_APP_VERSION": JSON.stringify(pkg.version),
  },
  optimizeDeps: {
    esbuildOptions: {
      loader: {
        ".js": "jsx",
      },
    },
  },
  server: {
    port: 3002,
    proxy: {
      "/api/v2/identity": {
        target: process.env.IDENTITY_URL || "http://localhost:3004",
        changeOrigin: true,
      },
      "/api/v2/tickets": {
        target: process.env.TICKETS_URL || "http://localhost:3005",
        changeOrigin: true,
      },
      "/api/v2/storage": {
        target: process.env.STORAGE_URL || "http://localhost:3003",
        changeOrigin: true,
      },
      "/api/v2/tenancy": {
        target: process.env.TENANCY_URL || "http://localhost:3002",
        changeOrigin: true,
      },
      "/api/v2/integrations": {
        target: process.env.INTEGRATIONS_URL || "http://localhost:3007",
        changeOrigin: true,
      },
      "/api/v2/knowledge": {
        target: process.env.KNOWLEDGE_URL || "http://localhost:3006",
        changeOrigin: true,
      },
      "/api/v2/admin": {
        target: process.env.ADMIN_URL || "http://localhost:3008",
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: "dist",
    sourcemap: false,
  },
}));
