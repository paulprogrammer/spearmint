const removeImports = require("next-remove-imports")();
const { version: appVersion } = require("./package.json");

module.exports = removeImports({
  reactStrictMode: false,
  output: "export",
  images: {
    unoptimized: true,
  },
  typescript: {
    ignoreBuildErrors: process.env.SKIP_TYPECHECK === "1",
  },
  env: {
    BASE_URL: process.env.BASE_URL,
    DASHBOARD_URL: process.env.DASHBOARD_URL,
    KNOWLEDGE_BASE_URL: process.env.KNOWLEDGE_BASE_URL,
    NEXT_PUBLIC_APP_VERSION: appVersion,
  },
});
