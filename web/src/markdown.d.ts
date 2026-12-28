/** Markdown imported without `?raw` is `docs/rules.md` as HTML (vite.config.ts). */
declare module '*.md' {
  const html: string;
  export default html;
}
