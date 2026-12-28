// `docs/rules.md` is the one copy of the rules. The app shows it without the points still to
// confirm (Dan, 2026-12-28): that section and the sentence that points to it are left out here.
const HIDDEN_SECTION = /^## To check with the family\n[\s\S]*?(?=^## |(?![\s\S]))/m;
const POINTER = / The few points still to confirm are listed at the end\./;

export function shownRules(markdown: string): string {
  return (
    markdown
      .replace(HIDDEN_SECTION, '')
      .replace(POINTER, '')
      // The sheet has its own title, so the page's title goes and sections sit one level under it.
      .replace(/^# .*\n+/, '')
      .replace(/^## /gm, '### ')
      .trimEnd()
  );
}
