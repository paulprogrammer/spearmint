---
description: Rules for reading, authoring, patching, and verifying llmlang (.llm / .llmi) code using the llm-mcp server.
---

# llmlang Authoring & Maintenance Rules (`llm-mcp`)

Whenever reading, writing, refactoring, or debugging `.llm` or `.llmi` files, consult the `llm-mcp` MCP server rather than guessing language syntax, builtin arities, or type rules from memory.

## 1. Consult `llm-mcp` for Language & Codebase Truth
* **`get_diagnostics`**: Run parser and semantic verification (`E000`–`E030`, type checks, affine ownership, and SQL `:param` checks) on modified `.llm` files before building container images.
* **`analyze_codebase` / `search_symbols` / `get_definition` / `find_callers` / `structural_search`**: Use `llm-mcp` to inspect existing shapes, functions, module signatures, and call sites instead of ad-hoc regex guessing.
* **`run_symbol_tests`**: Run targeted symbol tests via `llm-mcp` where available.

## 2. Prefer AST-Level Patching via `patch_symbol`
* `llm-mcp:patch_symbol` can span-splice and pre-validate edits (or create new top-level declarations with `create: true`) using compact `.llm` snippets (`new_source` or `new_body_llm`) directly in the AST, preserving unrelated code and comments.
* Prefer `patch_symbol` over raw text replacement when updating individual functions or shapes so syntax, arity, and semantic checks run before the edit lands.

## 3. Modern `llmlang` v1.1.1+ Idioms
* Use **early return (`R`)** to keep DB, auth, and validation guard clauses flat instead of deep nested `?` pyramids.
* Use **multi-way `match`** for HTTP status codes, role checks, and access-decision dispatch.
* Verify exact builtin arities (for example, `sf` takes 2 arguments: `haystack` and `needle`) via `get_diagnostics` to prevent silent prefix-arity bugs.
