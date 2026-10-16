# Accessibility & Internationalization

Status: **Phase 7A implemented.** This note records what was done, how to extend
it, and what remains.

## Accessibility

### Global (applies to every route)

- **Focus visibility** — a consistent `:focus-visible` ring is defined in
  `app/globals.css` for links, buttons, inputs, selects, textareas and
  `[tabindex]` elements, so keyboard users always see where focus is.
- **Reduced motion** — `@media (prefers-reduced-motion: reduce)` collapses
  animations/transitions and disables smooth scrolling, honoring OS settings
  (important because the UI uses `framer-motion` heavily).
- **Skip link** — a `.skip-link` ("Skip to content") is rendered first in
  `app/layout.tsx` and targets `#main-content`, which is present on every page's
  primary content container.

### Per-page fixes

- **Forms** — labels are now programmatically associated with their controls via
  `htmlFor`/`id` (login, signup, teacher studio, dashboard profile). Placeholder-only
  inputs got explicit `aria-label`s (class code, AI companion message box,
  classroom name/description).
- **Errors** — error banners use `role="alert"` so screen readers announce them.
- **Icon-only controls** — hamburger/close buttons have `aria-label`s and their
  icons are `aria-hidden`; nav items expose `aria-current="page"`.
- **Async actions** — submit buttons expose `aria-busy` while loading.

### Remaining / follow-up

- Full manual audit with a screen reader + axe/Lighthouse CI gate.
- The dashboard/classroom deep panels still contain many decorative emoji and
  custom-div interactions worth reviewing case by case.
- Add a Lighthouse a11y budget to CI (target ≥ 90).

## Internationalization (i18n)

### Design

Strings are resolved **client-side** from a cookie so pages stay **statically
prerendered** (using `cookies()` in the root layout would opt every route into
dynamic rendering). The pieces:

| File | Purpose |
|---|---|
| `lib/i18n/config.ts` | `locales`, `defaultLocale`, `LOCALE_COOKIE`, `localeLabels`, `localeDir`. |
| `lib/i18n/messages.ts` | Dotted-key catalogs (`en` is the fallback dictionary, `fa` the translation). |
| `lib/i18n/provider.tsx` | `I18nProvider` + `useI18n()` backed by `useSyncExternalStore`. |
| `components/LocaleSwitcher.tsx` | Accessible `<select>` persisted to the cookie. |

Key points:

- **No dependency added** — a ~90-line provider instead of a framework.
- **`useSyncExternalStore`** reads the cookie with a server snapshot of
  `defaultLocale`, so SSR and the first hydration render agree (no mismatch), then
  React re-renders with the stored locale.
- **`t(key, fallback?, vars?)`** returns the active locale's string, else the
  English string, else the inline fallback. **Untranslated UI keeps working** — you
  can migrate one string at a time.
- `{placeholder}` tokens are interpolated (e.g. `dash.welcome` → the user's name).
- `<html lang>` / `dir` are kept in sync; Persian (`fa`) renders **right-to-left**
  (`dir="rtl"`) and English left-to-right.

### Adding a language

1. Add the code to `locales` and a label in `localeLabels` (`config.ts`).
2. Add a catalog object in `messages.ts` (`Partial<Record<MessageKey, string>>`).
3. If RTL, add it to `RTL_LOCALES` in `config.ts` (Persian is already RTL).

### Currently translated surfaces

Login, signup, and the application chrome (dashboard sidebar/header, classroom
and teacher-studio headers). Brand names, dynamically generated lesson content
and the deep dashboard/classroom panels remain English; wrap them with
`t('key', 'English')` incrementally.

### Deferred

- Server-rendered locale (would trade static rendering for correct first paint).
- Message extraction tooling / pluralization (ICU) if catalogs grow.
- Persisting locale to the user profile (currently per-browser cookie).
