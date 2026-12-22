import tseslint from "typescript-eslint";

const STORAGE_RESTRICTION = [
  {
    selector: 'Identifier[name="localStorage"]',
    message:
      "Do not access localStorage directly. Use usePersistedState from ~lib/persisted-state or useFlags from store/flags.",
  },
  {
    selector: 'Identifier[name="sessionStorage"]',
    message:
      "Do not access sessionStorage directly. Use usePersistedState from ~lib/persisted-state.",
  },
];

const COOKIE_RESTRICTION = {
  selector: 'MemberExpression[object.name="document"][property.name="cookie"]',
  message:
    "Do not read or write document.cookie. Sessions use HttpOnly cookies managed by the identity service and Nginx BFF.",
};

const AUTH_HEADER_RESTRICTION = [
  {
    selector: 'Property[key.name="Authorization"]',
    message:
      "Do not construct Authorization headers in client code. Use authFetch/v2Fetch (HttpOnly cookie auth).",
  },
  {
    selector: 'Property[key.value="Authorization"]',
    message:
      "Do not construct Authorization headers in client code. Use authFetch/v2Fetch (HttpOnly cookie auth).",
  },
];

const RAW_FETCH_RESTRICTION = {
  selector: 'CallExpression[callee.name="fetch"]',
  message:
    "Do not call bare fetch() directly. Use authFetch from ~lib/auth or v2Fetch/v2Json from ~lib/v2-api.",
};

export default [
  {
    ignores: [
      "dist/**",
      "e2e/**",
      "node_modules/**",
      "public/**",
      "*.config.*",
      "eslint.config.mjs",
    ],
  },
  {
    files: ["**/*.{ts,tsx,js,jsx}"],
    languageOptions: {
      parser: tseslint.parser,
      parserOptions: {
        ecmaVersion: "latest",
        sourceType: "module",
        ecmaFeatures: { jsx: true },
      },
    },
    rules: {
      "no-restricted-imports": [
        "error",
        {
          paths: [
            {
              name: "cookies-next",
              message:
                "cookies-next is removed. Sessions use HttpOnly cookies managed by the identity service.",
            },
          ],
        },
      ],
      "no-restricted-syntax": [
        "error",
        COOKIE_RESTRICTION,
        ...STORAGE_RESTRICTION,
        ...AUTH_HEADER_RESTRICTION,
        RAW_FETCH_RESTRICTION,
      ],
    },
  },
  // Approved storage boundary: only lib/persisted-state.ts may touch localStorage
  {
    files: ["lib/persisted-state.ts"],
    rules: {
      "no-restricted-syntax": [
        "error",
        COOKIE_RESTRICTION,
        ...AUTH_HEADER_RESTRICTION,
        RAW_FETCH_RESTRICTION,
      ],
    },
  },
  // Approved HTTP boundary: lib/auth.ts wraps fetch()
  {
    files: ["lib/auth.ts"],
    rules: {
      "no-restricted-syntax": [
        "error",
        COOKIE_RESTRICTION,
        ...STORAGE_RESTRICTION,
        ...AUTH_HEADER_RESTRICTION,
      ],
    },
  },
  // Explicitly unauthenticated public surfaces may call bare fetch()
  {
    files: [
      "store/brand.tsx",
      "pages/auth/**/*.{ts,tsx}",
      "pages/kb/**/*.{ts,tsx}",
      "pages/public-tickets/**/*.{ts,tsx}",
    ],
    rules: {
      "no-restricted-syntax": [
        "error",
        COOKIE_RESTRICTION,
        ...STORAGE_RESTRICTION,
        ...AUTH_HEADER_RESTRICTION,
      ],
    },
  },
  // Unit tests may mock fetch / headers
  {
    files: ["**/__tests__/**/*.{ts,tsx}"],
    rules: {
      "no-restricted-syntax": "off",
    },
  },
];
