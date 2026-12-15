// ESLint for the frontend (AD-141). Run it with `npm run lint`.
// The ESLint packages live in lint/ with their own TypeScript 5.9, because typescript-eslint doesn't support
// the TypeScript 7 the app builds with. Linting only parses the code; `npm run typecheck` does the type checking.
import { createRequire } from "node:module";

const require = createRequire(new URL("./lint/package.json", import.meta.url));
const js = require("@eslint/js");
const globals = require("globals");
const reactHooks = require("eslint-plugin-react-hooks");
const tseslint = require("typescript-eslint");

export default tseslint.config(
  { ignores: ["dist", "coverage", "lint", "playwright-report", "test-results"] },
  {
    files: ["**/*.{ts,tsx}"],
    extends: [js.configs.recommended, ...tseslint.configs.recommended],
    languageOptions: {
      ecmaVersion: 2022,
      globals: { ...globals.browser, ...globals.node },
    },
    plugins: { "react-hooks": reactHooks },
    rules: {
      ...reactHooks.configs.recommended.rules,
    },
  },
);
