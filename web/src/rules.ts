// The rules, readable from every screen (spec §3). The button and sheet sit outside `#app`, so
// redrawing the table never closes them. The HTML is built from this repo's `docs/rules.md`.
import '@djwirzz/components/button';
import '@djwirzz/components/sheet';
import html from '../../docs/rules.md';

export function mountRules(parent: HTMLElement): void {
  const open = document.createElement('pb-button');
  open.className = 'rules-open';
  open.variant = 'quiet';
  open.textContent = 'Rules';

  const sheet = document.createElement('pb-sheet');
  sheet.label = 'Rules';
  const text = document.createElement('div');
  text.className = 'rules';
  text.innerHTML = html;
  sheet.append(text);

  open.addEventListener('click', () => {
    sheet.open = true;
  });
  parent.append(open, sheet);
}
