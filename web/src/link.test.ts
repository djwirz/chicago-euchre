import { describe, expect, it, vi } from 'vitest';
import { reloadOnNewLink } from './link.ts';

describe('invite link', () => {
  it('starts again when another link is opened in the same tab', () => {
    const reload = vi.fn();
    reloadOnNewLink(window, reload);
    window.dispatchEvent(new HashChangeEvent('hashchange'));
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it('does not start again when the page writes the address itself', async () => {
    const reload = vi.fn();
    reloadOnNewLink(window, reload);
    history.replaceState(null, '', '#t=abc');
    await new Promise((done) => setTimeout(done, 10));
    expect(reload).not.toHaveBeenCalled();
  });
});
