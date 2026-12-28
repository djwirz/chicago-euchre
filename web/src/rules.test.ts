import { beforeEach, describe, expect, it } from 'vitest';
import html from '../../docs/rules.md';
import source from '../../docs/rules.md?raw';
import { mountRules } from './rules.ts';
import { shownRules } from './rules-text.ts';

const page = () => {
  const node = document.createElement('div');
  node.innerHTML = html;
  return node;
};

describe('the rules text', () => {
  it('shows every section of docs/rules.md but the points to confirm', () => {
    const sections = [...source.matchAll(/^## (.+)$/gm)].map((m) => m[1]);
    expect(sections).toContain('To check with the family');
    expect([...page().querySelectorAll('h3')].map((h) => h.textContent)).toEqual(
      sections.filter((s) => s !== 'To check with the family'),
    );
  });

  it('leaves nothing that points at the hidden section', () => {
    expect(page().textContent).not.toMatch(/to check|to confirm|Is the game to 40/i);
    expect(page().textContent).toContain('The app follows this page.');
  });

  it('keeps a section that comes after the hidden one', () => {
    const made = '# T\n\n## To check with the family\n1. x\n\n## Later\ny\n';
    expect(shownRules(made)).toBe('### Later\ny');
  });

  it('renders the tables and lists, with no markdown left over', () => {
    expect(page().querySelectorAll('table')).toHaveLength(3);
    expect(page().querySelectorAll('li').length).toBeGreaterThan(5);
    expect(page().textContent).not.toMatch(/\*\*|\|--|^#/m);
  });
});

describe('the rules button', () => {
  beforeEach(() => {
    HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) {
      this.open = true;
    };
    HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) {
      this.open = false;
    };
    document.body.replaceChildren();
  });

  it('opens a sheet holding the rules', async () => {
    mountRules(document.body);
    const sheet = document.querySelector('pb-sheet')!;
    expect(sheet.open).toBe(false);
    document.querySelector('pb-button')!.click();
    await sheet.updateComplete;
    expect(sheet.open).toBe(true);
    expect(sheet.textContent).toContain('Right bower');
  });
});
