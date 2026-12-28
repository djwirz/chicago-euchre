// The invite link. No table logic here: just the address and what the page says about a bad one.

/** Said instead of the banner's own words, which blame a restart; tables survive one. */
export const MISSING_WORDS = 'No such table. The link may be wrong or too old.';

/**
 * A link opened in a tab that already has the page only changes what is after `#`, which loads
 * nothing. Start again from the new address. The page's own `replaceState` does not fire this.
 */
export function reloadOnNewLink(
  target: EventTarget = window,
  reload: () => void = () => location.reload(),
): void {
  target.addEventListener('hashchange', () => reload());
}
