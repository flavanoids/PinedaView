// SPDX-License-Identifier: Apache-2.0
// The target lint standard (overhaul Phase 0): typescript-eslint's strict and
// stylistic type-checked sets. Existing findings are listed, per file and
// rule, in eslint-suppressions.json; eslint fails on anything above those
// counts, so the list only shrinks. After fixing some, run
// `pnpm exec eslint . --prune-suppressions` to lower it. Inline disable
// comments are not used (scripts/dev/suppressions.py holds them to a baseline).
import js from "@eslint/js";
import svelte from "eslint-plugin-svelte";
import globals from "globals";
import ts from "typescript-eslint";

export default [
  { ignores: ["dist/", "node_modules/", "coverage/"] },
  js.configs.recommended,
  ...ts.configs.strictTypeChecked,
  ...ts.configs.stylisticTypeChecked,
  ...svelte.configs["flat/recommended"],
  {
    languageOptions: {
      globals: { ...globals.browser, ...globals.node },
      parserOptions: {
        projectService: true,
        tsconfigRootDir: import.meta.dirname,
        extraFileExtensions: [".svelte"],
      },
    },
    linterOptions: { reportUnusedDisableDirectives: "error" },
    rules: {
      "@typescript-eslint/no-unused-vars": [
        "error",
        { argsIgnorePattern: "^_", varsIgnorePattern: "^_" },
      ],
      // Numbers in template strings are how CSS lengths, transforms and
      // URLs are written here ("${x}px"); anything else (objects, unions with
      // undefined) still has to be turned into text on purpose.
      "@typescript-eslint/restrict-template-expressions": [
        "error",
        { allowNumber: true },
      ],
    },
  },
  {
    files: ["**/*.svelte"],
    languageOptions: {
      parserOptions: { parser: ts.parser },
    },
  },
  // Config files sit outside the type-checked project.
  { files: ["*.config.js", "*.config.ts"], ...ts.configs.disableTypeChecked },
];
