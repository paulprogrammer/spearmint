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

function withSessionCookie(target: string) {
  return {
    target,
    changeOrigin: true,
    configure(proxy: any) {
      proxy.on("proxyReq", (proxyReq: any, req: any) => {
        if (proxyReq.getHeader("authorization")) return;
        const cookie = req.headers.cookie || "";
        const match = cookie.match(/(?:^|;\s*)session=([^;]+)/);
        if (match) {
          proxyReq.setHeader("Authorization", `Bearer ${decodeURIComponent(match[1])}`);
        }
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
      "/api/v2/identity": withSessionCookie(process.env.IDENTITY_URL || "http://localhost:3004"),
      "/api/v2/tickets": withSessionCookie(process.env.TICKETS_URL || "http://localhost:3005"),
      "/api/v2/storage": withSessionCookie(process.env.STORAGE_URL || "http://localhost:3003"),
      "/api/v2/tenancy": withSessionCookie(process.env.TENANCY_URL || "http://localhost:3002"),
      "/api/v2/integrations": withSessionCookie(process.env.INTEGRATIONS_URL || "http://localhost:3007"),
      "/api/v2/knowledge": withSessionCookie(process.env.KNOWLEDGE_URL || "http://localhost:3006"),
      "/api/v2/admin": withSessionCookie(process.env.ADMIN_URL || "http://localhost:3008"),
    },
  },
  build: {
    outDir: "dist",
    sourcemap: false,
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (!id.includes("node_modules")) return;
          if (/\/node_modules\/(react|react-dom|react-router|react-router-dom|scheduler)\//.test(id)) {
            return "vendor-react";
          }
          if (id.includes("/@tanstack/")) {
            return "vendor-query";
          }
          if (id.includes("/@radix-ui/") || id.includes("/@headlessui/") || id.includes("/cmdk/")) {
            return "vendor-ui";
          }
          if (id.includes("/lucide-react/") || id.includes("/@heroicons/")) {
            return "vendor-icons";
          }
          if (/\/node_modules\/(unified|remark-|rehype-|mdast-|hast-|micromark|unist-|vfile|property-information)/.test(id)) {
            return "vendor-markdown";
          }
        },
      },
    },
  },
}));
