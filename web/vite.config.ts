import { marked } from 'marked';
import { defineConfig } from 'vitest/config';
import type { Plugin } from 'vite';
import { shownRules } from './src/rules-text.ts';

/** Importing `docs/rules.md` gives HTML made at build time, so the phone gets no markdown parser. */
function rules(): Plugin {
  return {
    name: 'rules',
    transform(markdown, id) {
      if (!id.endsWith('/docs/rules.md')) return;
      const html = marked.parse(shownRules(markdown), { async: false });
      return { code: `export default ${JSON.stringify(html)};`, map: null };
    },
  };
}

export default defineConfig({
  plugins: [rules()],
  build: { target: 'es2022' },
  // The rules live outside `web/`, so the dev server has to be let at them.
  server: { fs: { allow: ['.', '../docs'] } },
  test: { environment: 'jsdom', setupFiles: ['./src/test-setup.ts'] },
});
