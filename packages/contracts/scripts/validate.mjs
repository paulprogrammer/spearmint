import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const v2Dir = path.resolve(__dirname, "../v2");
const VALID_ACCESS = new Set(["public", "portal", "tenant_admin", "staff", "admin", "worker"]);
const HTTP_METHODS = new Set(["get", "post", "put", "patch", "delete", "head", "options"]);

const docCache = new Map();

function loadYaml(filePath) {
  const abs = path.resolve(filePath);
  if (docCache.has(abs)) return docCache.get(abs);
  const raw = execFileSync("yq", ["-o=json", ".", abs], { encoding: "utf8" });
  const parsed = JSON.parse(raw);
  docCache.set(abs, parsed);
  return parsed;
}

function resolvePointer(doc, pointer) {
  if (!pointer || pointer === "/") return doc;
  const parts = pointer
    .replace(/^#\//, "")
    .split("/")
    .map((p) => p.replace(/~1/g, "/").replace(/~0/g, "~"));
  let cur = doc;
  for (const part of parts) {
    if (cur === null || typeof cur !== "object" || !(part in cur)) {
      return undefined;
    }
    cur = cur[part];
  }
  return cur;
}

function collectRefs(node, refs = []) {
  if (Array.isArray(node)) {
    for (const item of node) collectRefs(item, refs);
  } else if (node && typeof node === "object") {
    if (typeof node.$ref === "string") {
      refs.push(node.$ref);
    }
    for (const val of Object.values(node)) {
      collectRefs(val, refs);
    }
  }
  return refs;
}

const errors = [];
let totalRefs = 0;
let totalOperations = 0;
let totalSchemas = 0;

function validateRefs(filePath, doc) {
  const refs = collectRefs(doc);
  for (const ref of refs) {
    totalRefs++;
    const [targetFile, fragment] = ref.split("#");
    const resolvedFile = targetFile
      ? path.resolve(path.dirname(filePath), targetFile)
      : path.resolve(filePath);
    if (!fs.existsSync(resolvedFile)) {
      errors.push(`${path.relative(v2Dir, filePath)}: broken $ref file "${ref}"`);
      continue;
    }
    const targetDoc = loadYaml(resolvedFile);
    if (fragment) {
      const target = resolvePointer(targetDoc, `#${fragment}`);
      if (target === undefined) {
        errors.push(`${path.relative(v2Dir, filePath)}: broken $ref pointer "${ref}"`);
      }
    }
  }
}

// 1. Validate common schemas
const commonDir = path.join(v2Dir, "common");
for (const file of fs.readdirSync(commonDir).filter((f) => f.endsWith(".yaml")).sort()) {
  const fp = path.join(commonDir, file);
  const doc = loadYaml(fp);
  validateRefs(fp, doc);
}

// 2. Validate domain OpenAPI 3.1.0 specs
const domainsDir = path.join(v2Dir, "domains");
const domainFiles = fs.readdirSync(domainsDir).filter((f) => f.endsWith(".yaml")).sort();
const seenOperationIds = new Map();

for (const file of domainFiles) {
  const fp = path.join(domainsDir, file);
  const rel = path.relative(v2Dir, fp);
  const doc = loadYaml(fp);

  if (doc.openapi !== "3.1.0") {
    errors.push(`${rel}: expected openapi "3.1.0", got "${doc.openapi}"`);
  }
  if (!doc.servers?.[0]?.url?.startsWith("/api/v2/")) {
    errors.push(`${rel}: servers[0].url must start with "/api/v2/"`);
  }

  validateRefs(fp, doc);

  // Enforce strict DTOs on components.schemas
  const schemas = doc.components?.schemas || {};
  for (const [name, schema] of Object.entries(schemas)) {
    totalSchemas++;
    if (schema.type === "object" && schema.additionalProperties === undefined) {
      errors.push(`${rel}: schema "${name}" must explicitly set additionalProperties`);
    }
  }

  // Enforce operationId, x-access, and security invariants on all domain operations
  const paths = doc.paths || {};
  for (const [routePath, pathItem] of Object.entries(paths)) {
    if (pathItem.$ref) continue; // Health probes validated via common/health.yaml
    for (const [method, op] of Object.entries(pathItem)) {
      if (!HTTP_METHODS.has(method)) continue;
      totalOperations++;

      if (!op.operationId) {
        errors.push(`${rel}: ${method.toUpperCase()} ${routePath} missing operationId`);
      } else if (seenOperationIds.has(op.operationId)) {
        errors.push(
          `${rel}: duplicate operationId "${op.operationId}" (already defined in ${seenOperationIds.get(op.operationId)})`
        );
      } else {
        seenOperationIds.set(op.operationId, rel);
      }

      const access = op["x-access"];
      if (!VALID_ACCESS.has(access)) {
        errors.push(
          `${rel}: ${method.toUpperCase()} ${routePath} has invalid or missing x-access ("${access}")`
        );
      }

      if (access && access !== "public" && (!Array.isArray(op.security) || op.security.length === 0)) {
        errors.push(
          `${rel}: ${method.toUpperCase()} ${routePath} (x-access: ${access}) must declare security`
        );
      }
    }
  }
}

// 3. Validate root aggregated openapi.yaml
const rootFile = path.join(v2Dir, "openapi.yaml");
const rootDoc = loadYaml(rootFile);
if (rootDoc.openapi !== "3.1.0") {
  errors.push(`openapi.yaml: expected openapi "3.1.0", got "${rootDoc.openapi}"`);
}
validateRefs(rootFile, rootDoc);

if (errors.length > 0) {
  console.error(`Contract validation FAILED (${errors.length} error(s)):`);
  for (const err of errors) {
    console.error(`  - ${err}`);
  }
  process.exit(1);
}

console.log(
  `Contract validation PASSED: ${domainFiles.length} domains, ${totalOperations} operations, ${totalSchemas} domain schemas, ${totalRefs} $refs verified.`
);
