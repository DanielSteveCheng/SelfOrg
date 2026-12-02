// ESLint for the desktop app: `npm run lint` (also part of `npm test`).
//
// Rule of this project: lint warnings are fixed, never silenced.
// - `noInlineConfig`: comments that switch rules off do nothing here (and are reported).
// - `ban-ts-comment`: TypeScript's ignore / expect-error / nocheck comments are errors.
// - scripts/check_no_lint_disable.py fails `npm run lint` (and the Python tests) if any such
//   comment appears anywhere in the repo. Change a rule here, for everyone, with a reason.
import js from "@eslint/js";
import reactHooks from "eslint-plugin-react-hooks";
import globals from "globals";
import tseslint from "typescript-eslint";

export default tseslint.config(
  { ignores: ["dist/", "node_modules/", "test-results/", "playwright-report/", "build/", "release/"] },
  {
    linterOptions: { noInlineConfig: true, reportUnusedInlineConfigs: "error" },
  },
  js.configs.recommended,
  ...tseslint.configs.recommended,
  {
    files: ["src/**/*.{ts,tsx}"],
    languageOptions: { globals: globals.browser },
    plugins: { "react-hooks": reactHooks },
    rules: {
      ...reactHooks.configs.recommended.rules,
    },
  },
  {
    files: ["**/*.{ts,tsx}"],
    rules: {
      "@typescript-eslint/ban-ts-comment": "error",
      "@typescript-eslint/no-unused-vars": ["error", { argsIgnorePattern: "^_", varsIgnorePattern: "^_" }],
    },
  },
  {
    files: ["tests/**/*.ts", "*.config.{js,ts}"],
    languageOptions: { globals: globals.node },
  },
  {
    files: ["electron/**/*.cjs"],
    languageOptions: { sourceType: "commonjs", globals: globals.node },
    rules: { "@typescript-eslint/no-require-imports": "off" },
  },
);
