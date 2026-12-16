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
    "process.env.BASE_URL": JSON.stringify(process.env.BASE_URL || ""),
    "process.env.DASHBOARD_URL": JSON.stringify(
      process.env.DASHBOARD_URL || ""
    ),
    "process.env.KNOWLEDGE_BASE_URL": JSON.stringify(
      process.env.KNOWLEDGE_BASE_URL || ""
    ),
    "process.env.NEXT_PUBLIC_KNOWLEDGE_BASE_URL": JSON.stringify(
      process.env.KNOWLEDGE_BASE_URL || ""
    ),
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
      "/api/v1": {
        target: process.env.API_URL || "http://localhost:3001",
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: "dist",
    sourcemap: false,
  },
}));
