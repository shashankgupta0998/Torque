# DESIGN_SYSTEM.md
# Torqe — Vehicle Service Booking Platform
# READ THIS BEFORE WRITING ANY UI CODE

---

## Stack
- **UI:** shadcn/ui + Tailwind CSS
- **Framework:** React.js + Vite (NOT Next.js)
- **Font:** DM Sans (via Google Fonts CDN) — weights 400, 500, 600, 700, 800
- **Icons:** Lucide React
- **Theme:** Light + Dark. User-toggled. Persisted to localStorage. Respects OS preference on first load.
- **Components live at:** `@/design-system` — import from here ONLY, never from `@/components/ui` directly

**Font import (index.html):**
```html
<link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700;800&display=swap" rel="stylesheet">
```

---

## §1. Theme System Architecture

### How it works
- Tailwind `darkMode: 'class'` strategy — the `dark` class is toggled on `<html>`
- All colors defined as **CSS variables** in `globals.css` — one variable name, two values (light + dark)
- Components use **semantic CSS variable names** via Tailwind — never hardcoded light or dark hex values
- Theme choice persisted to `localStorage` key: `torqe-theme`
- On first load: check `localStorage` → if empty, check `prefers-color-scheme` → default to light

### Theme toggle location
- **Navbar** (all portals): top-right, icon button — Sun icon in dark mode, Moon icon in light mode
- **Mobile**: same icon button in the top bar

---

## §2. CSS Variables — globals.css

```css
/* src/globals.css */

@tailwind base;
@tailwind components;
@tailwind utilities;

@layer base {
  /* ── LIGHT THEME (default) ── */
  :root {
    /* Brand */
    --color-brand:          #1E40AF;
    --color-brand-hover:    #1E3A8A;
    --color-brand-light:    #EFF6FF;
    --color-brand-muted:    #BFDBFE;

    /* Page structure */
    --color-bg-page:        #F9FAFB;  /* outer page background */
    --color-bg-surface:     #FFFFFF;  /* cards, panels, modals */
    --color-bg-subtle:      #F3F4F6;  /* sidebar, input bg, hover bg */
    --color-bg-input:       #FFFFFF;  /* form inputs */

    /* Borders */
    --color-border:         #E5E7EB;  /* default border */
    --color-border-strong:  #D1D5DB;  /* focused / prominent borders */

    /* Text */
    --color-text-heading:   #111827;  /* page titles, headings */
    --color-text-body:      #374151;  /* default body text */
    --color-text-secondary: #6B7280;  /* labels, captions, helper text */
    --color-text-muted:     #9CA3AF;  /* placeholders, timestamps */
    --color-text-disabled:  #D1D5DB;  /* disabled states */
    --color-text-inverse:   #FFFFFF;  /* text on dark/brand backgrounds */

    /* Booking status — light */
    --color-status-pending-bg:   #FEF3C7;
    --color-status-pending-text: #B45309;
    --color-status-confirmed-bg:   #DBEAFE;
    --color-status-confirmed-text: #1D4ED8;
    --color-status-progress-bg:   #EDE9FE;
    --color-status-progress-text: #7C3AED;
    --color-status-awaiting-bg:   #FFEDD5;
    --color-status-awaiting-text: #C2410C;
    --color-status-ready-bg:   #DCFCE7;
    --color-status-ready-text: #15803D;
    --color-status-completed-bg:   #F3F4F6;
    --color-status-completed-text: #374151;
    --color-status-cancelled-bg:   #FEE2E2;
    --color-status-cancelled-text: #B91C1C;

    /* Semantic */
    --color-success:        #16A34A;
    --color-success-bg:     #F0FDF4;
    --color-warning:        #D97706;
    --color-warning-bg:     #FFFBEB;
    --color-error:          #DC2626;
    --color-error-bg:       #FEF2F2;
    --color-info:           #2563EB;
    --color-info-bg:        #EFF6FF;

    /* Shadows — lighter in light mode */
    --shadow-sm: 0 1px 3px rgba(0,0,0,0.08), 0 1px 2px rgba(0,0,0,0.04);
    --shadow-md: 0 4px 12px rgba(0,0,0,0.10);
    --shadow-lg: 0 8px 24px rgba(0,0,0,0.12);
    --shadow-xl: 0 16px 48px rgba(0,0,0,0.15);
  }

  /* ── DARK THEME ── */
  .dark {
    /* Brand — slightly brighter so it reads on dark bg */
    --color-brand:          #3B82F6;
    --color-brand-hover:    #60A5FA;
    --color-brand-light:    #1E3A5F;
    --color-brand-muted:    #1E40AF;

    /* Page structure */
    --color-bg-page:        #0F172A;  /* deepest dark — outer bg */
    --color-bg-surface:     #1E293B;  /* cards, panels, modals */
    --color-bg-subtle:      #334155;  /* sidebar, hover bg, input bg */
    --color-bg-input:       #1E293B;  /* form inputs */

    /* Borders */
    --color-border:         #334155;
    --color-border-strong:  #475569;

    /* Text */
    --color-text-heading:   #F1F5F9;
    --color-text-body:      #CBD5E1;
    --color-text-secondary: #94A3B8;
    --color-text-muted:     #64748B;
    --color-text-disabled:  #475569;
    --color-text-inverse:   #0F172A;

    /* Booking status — dark (muted, still readable) */
    --color-status-pending-bg:   #422006;
    --color-status-pending-text: #FCD34D;
    --color-status-confirmed-bg:   #1E3A5F;
    --color-status-confirmed-text: #93C5FD;
    --color-status-progress-bg:   #2E1065;
    --color-status-progress-text: #C4B5FD;
    --color-status-awaiting-bg:   #431407;
    --color-status-awaiting-text: #FDBA74;
    --color-status-ready-bg:   #052E16;
    --color-status-ready-text: #86EFAC;
    --color-status-completed-bg:   #1E293B;
    --color-status-completed-text: #94A3B8;
    --color-status-cancelled-bg:   #450A0A;
    --color-status-cancelled-text: #FCA5A5;

    /* Semantic */
    --color-success:        #4ADE80;
    --color-success-bg:     #052E16;
    --color-warning:        #FCD34D;
    --color-warning-bg:     #422006;
    --color-error:          #F87171;
    --color-error-bg:       #450A0A;
    --color-info:           #60A5FA;
    --color-info-bg:        #1E3A5F;

    /* Shadows — stronger in dark (use dark color, not black) */
    --shadow-sm: 0 1px 3px rgba(0,0,0,0.40), 0 1px 2px rgba(0,0,0,0.30);
    --shadow-md: 0 4px 12px rgba(0,0,0,0.50);
    --shadow-lg: 0 8px 24px rgba(0,0,0,0.55);
    --shadow-xl: 0 16px 48px rgba(0,0,0,0.60);
  }

  /* Global base styles */
  body {
    font-family: 'DM Sans', system-ui, sans-serif;
    background-color: var(--color-bg-page);
    color: var(--color-text-body);
    transition: background-color 200ms ease, color 200ms ease;
  }
}
```

---

## §3. Tailwind Config — tailwind.config.js

```js
/** @type {import('tailwindcss').Config} */
export default {
  content: [
    './index.html',
    './src/**/*.{js,ts,jsx,tsx}',
  ],

  // REQUIRED for dark mode toggle to work
  darkMode: 'class',

  theme: {
    extend: {
      fontFamily: {
        sans: ['DM Sans', 'system-ui', 'sans-serif'],
      },

      // Map CSS variables to Tailwind utility classes
      colors: {
        brand: {
          DEFAULT: 'var(--color-brand)',
          hover:   'var(--color-brand-hover)',
          light:   'var(--color-brand-light)',
          muted:   'var(--color-brand-muted)',
        },
        surface: {
          page:    'var(--color-bg-page)',
          DEFAULT: 'var(--color-bg-surface)',
          subtle:  'var(--color-bg-subtle)',
          input:   'var(--color-bg-input)',
        },
        border: {
          DEFAULT: 'var(--color-border)',
          strong:  'var(--color-border-strong)',
        },
        content: {
          heading:   'var(--color-text-heading)',
          body:      'var(--color-text-body)',
          secondary: 'var(--color-text-secondary)',
          muted:     'var(--color-text-muted)',
          disabled:  'var(--color-text-disabled)',
          inverse:   'var(--color-text-inverse)',
        },
        status: {
          'pending-bg':       'var(--color-status-pending-bg)',
          'pending-text':     'var(--color-status-pending-text)',
          'confirmed-bg':     'var(--color-status-confirmed-bg)',
          'confirmed-text':   'var(--color-status-confirmed-text)',
          'progress-bg':      'var(--color-status-progress-bg)',
          'progress-text':    'var(--color-status-progress-text)',
          'awaiting-bg':      'var(--color-status-awaiting-bg)',
          'awaiting-text':    'var(--color-status-awaiting-text)',
          'ready-bg':         'var(--color-status-ready-bg)',
          'ready-text':       'var(--color-status-ready-text)',
          'completed-bg':     'var(--color-status-completed-bg)',
          'completed-text':   'var(--color-status-completed-text)',
          'cancelled-bg':     'var(--color-status-cancelled-bg)',
          'cancelled-text':   'var(--color-status-cancelled-text)',
        },
        success: {
          DEFAULT: 'var(--color-success)',
          bg:      'var(--color-success-bg)',
        },
        warning: {
          DEFAULT: 'var(--color-warning)',
          bg:      'var(--color-warning-bg)',
        },
        error: {
          DEFAULT: 'var(--color-error)',
          bg:      'var(--color-error-bg)',
        },
        info: {
          DEFAULT: 'var(--color-info)',
          bg:      'var(--color-info-bg)',
        },
      },

      borderRadius: {
        sm:  '6px',
        md:  '8px',
        lg:  '12px',
        xl:  '16px',
      },

      boxShadow: {
        sm: 'var(--shadow-sm)',
        md: 'var(--shadow-md)',
        lg: 'var(--shadow-lg)',
        xl: 'var(--shadow-xl)',
      },
    },
  },
  plugins: [],
}
```

---

## §4. Theme Provider — useTheme hook

```tsx
// src/design-system/theme/useTheme.ts

import { useState, useEffect } from 'react'

type Theme = 'light' | 'dark'

const STORAGE_KEY = 'torqe-theme'

export function useTheme() {
  const [theme, setTheme] = useState<Theme>(() => {
    // 1. Check localStorage first
    const stored = localStorage.getItem(STORAGE_KEY) as Theme | null
    if (stored === 'light' || stored === 'dark') return stored

    // 2. Fall back to OS preference
    return window.matchMedia('(prefers-color-scheme: dark)').matches
      ? 'dark'
      : 'light'
  })

  useEffect(() => {
    const root = document.documentElement

    if (theme === 'dark') {
      root.classList.add('dark')
    } else {
      root.classList.remove('dark')
    }

    localStorage.setItem(STORAGE_KEY, theme)
  }, [theme])

  const toggleTheme = () =>
    setTheme(prev => (prev === 'light' ? 'dark' : 'light'))

  return { theme, toggleTheme, isDark: theme === 'dark' }
}
```

```tsx
// src/design-system/theme/ThemeContext.tsx
// Wrap your app root with this so any component can call useTheme()

import { createContext, useContext, ReactNode } from 'react'
import { useTheme } from './useTheme'

type ThemeContextType = ReturnType<typeof useTheme>

const ThemeContext = createContext<ThemeContextType | null>(null)

export function ThemeProvider({ children }: { children: ReactNode }) {
  const theme = useTheme()
  return (
    <ThemeContext.Provider value={theme}>
      {children}
    </ThemeContext.Provider>
  )
}

export function useThemeContext() {
  const ctx = useContext(ThemeContext)
  if (!ctx) throw new Error('useThemeContext must be used inside ThemeProvider')
  return ctx
}
```

```tsx
// src/main.tsx — wrap app with ThemeProvider

import { ThemeProvider } from '@/design-system/theme/ThemeContext'

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <ThemeProvider>
      <App />
    </ThemeProvider>
  </React.StrictMode>
)
```

---

## §5. ThemeToggle Component

```tsx
// src/design-system/components/ThemeToggle.tsx

import { Sun, Moon } from 'lucide-react'
import { useThemeContext } from '@/design-system/theme/ThemeContext'

interface ThemeToggleProps {
  className?: string
}

export function ThemeToggle({ className = '' }: ThemeToggleProps) {
  const { isDark, toggleTheme } = useThemeContext()

  return (
    <button
      onClick={toggleTheme}
      aria-label={isDark ? 'Switch to light mode' : 'Switch to dark mode'}
      className={`
        inline-flex items-center justify-center
        h-9 w-9 rounded-md
        text-content-secondary
        hover:text-content-body hover:bg-surface-subtle
        transition-colors duration-150
        focus-visible:outline-none focus-visible:ring-2
        focus-visible:ring-brand focus-visible:ring-offset-2
        focus-visible:ring-offset-surface
        ${className}
      `}
    >
      {isDark
        ? <Sun size={18} strokeWidth={2} />
        : <Moon size={18} strokeWidth={2} />
      }
    </button>
  )
}
```

**Place ThemeToggle in every portal navbar:**
```tsx
// In CustomerLayout, ProviderLayout, DriverLayout, AdminLayout navbars:
import { ThemeToggle } from '@/design-system'

// In the top-right of the navbar:
<nav>
  {/* other nav items */}
  <ThemeToggle />
</nav>
```

---

## §6. Colors — How to Use in Components

**Always use semantic CSS variable tokens via Tailwind. NEVER hardcode hex or use raw gray-X classes.**

```
BACKGROUNDS:
bg-surface-page     → outer page bg       (white / dark navy)
bg-surface          → cards, panels       (white / dark slate)
bg-surface-subtle   → sidebar, hover      (light gray / medium slate)
bg-surface-input    → form inputs         (white / dark slate)

BORDERS:
border-border        → default borders
border-border-strong → focused, prominent

TEXT:
text-content-heading   → headings, page titles
text-content-body      → default body text
text-content-secondary → labels, captions
text-content-muted     → placeholders, timestamps
text-content-inverse   → text on dark/brand bg

BRAND:
bg-brand            → primary buttons, CTAs
bg-brand-hover      → button hover state
bg-brand-light      → tinted surfaces, brand badge bg
text-brand          → links, active nav items

BOOKING STATUS (use StatusBadge component — never directly):
bg-status-pending-bg   text-status-pending-text
bg-status-confirmed-bg text-status-confirmed-text
bg-status-progress-bg  text-status-progress-text
bg-status-awaiting-bg  text-status-awaiting-text
bg-status-ready-bg     text-status-ready-text
bg-status-completed-bg text-status-completed-text
bg-status-cancelled-bg text-status-cancelled-text

SEMANTIC:
bg-success-bg text-success
bg-warning-bg text-warning
bg-error-bg   text-error
bg-info-bg    text-info
```

**Card example — correct dark-mode-aware pattern:**
```tsx
// ✅ CORRECT — works in both light and dark
<div className="bg-surface border border-border rounded-lg p-4 shadow-sm">
  <h3 className="text-content-heading text-lg font-semibold">Booking #1234</h3>
  <p className="text-content-secondary text-sm mt-1">Toyota Camry · Oil Change</p>
  <p className="text-content-muted text-xs mt-2">04 Mar 2026</p>
</div>

// ❌ WRONG — hardcoded, breaks in dark mode
<div className="bg-white border border-gray-200 rounded-lg p-4">
  <h3 className="text-gray-900 text-lg font-semibold">Booking #1234</h3>
  <p className="text-gray-500 text-sm mt-1">Toyota Camry · Oil Change</p>
</div>
```

**Form field example:**
```tsx
// ✅ CORRECT
<div className="space-y-1">
  <label className="text-sm font-medium text-content-body">
    Service Type <span className="text-error">*</span>
  </label>
  <input className="
    w-full px-3 py-2 rounded-md text-sm
    bg-surface-input border border-border
    text-content-body placeholder:text-content-muted
    focus:outline-none focus:ring-2 focus:ring-brand focus:border-transparent
    transition-colors duration-150
  " />
  {error && <p className="text-xs text-error">{error}</p>}
</div>
```

**Button example:**
```tsx
// Primary button — works in both themes
<button className="
  bg-brand hover:bg-brand-hover
  text-content-inverse
  px-4 py-2 rounded-md text-sm font-semibold
  transition-colors duration-150
  focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand focus-visible:ring-offset-2
  focus-visible:ring-offset-surface
  disabled:opacity-50 disabled:cursor-not-allowed
">
  Book Now
</button>
```

---

## §7. Typography — DM Sans, exact scale

```
text-xs    11px / 400   timestamps, meta labels, badge text
text-sm    13px / 400   captions, form helper text, table cells
text-base  15px / 400   body text, descriptions (default)
text-lg    17px / 500   card titles, form labels
text-xl    20px / 600   section headers, modal titles
text-2xl   24px / 700   page titles
text-3xl   30px / 700   dashboard headers
text-4xl   36px / 800   landing hero only
```

**Typography rules:**
- ❌ NEVER more than 2 font weights on one screen
- ❌ NEVER `text-xs` for body content — only timestamps, badges, meta
- ❌ NEVER `text-gray-X` directly — use `text-content-*` tokens
- ✅ ALWAYS `max-w-prose` on description/paragraph blocks
- ✅ ALWAYS form labels: `text-sm font-medium text-content-body`
- ✅ ALWAYS page titles: `text-2xl font-bold text-content-heading`

---

## §8. Spacing — base unit 4px, multiples ONLY

```
p-1  =  4px   icon gaps, tight badge padding
p-2  =  8px   compact: tag padding, small button pad
p-3  = 12px   button padding-y, form field internal
p-4  = 16px   card padding mobile                    ← mobile default
p-5  = 20px   form group spacing
p-6  = 24px   card padding desktop                   ← desktop default
p-8  = 32px   section margins
p-10 = 40px   large section gaps
p-12 = 48px   page-level vertical sections
```

**Rules:**
- ❌ NEVER arbitrary spacing like `p-[13px]` or `mt-[7px]`
- ✅ ALWAYS card padding: `p-4 md:p-6`
- ✅ ALWAYS form field gaps: `space-y-4`
- ✅ ALWAYS page horizontal padding: `px-4 md:px-6 lg:px-8`

---

## §9. Shape, Shadow, Motion

**Border radius:**
```
rounded-sm    6px     badges, status chips, small tags
rounded-md    8px     inputs, secondary buttons
rounded-lg    12px    cards, dropdowns, tooltips
rounded-xl    16px    modals, bottom sheets, large panels
rounded-full  9999px  pill badges, avatar, icon buttons
```

**Shadows (CSS variable-backed — automatically adjust per theme):**
```
shadow-sm   → cards at rest
shadow-md   → modals, dropdowns, date pickers
shadow-lg   → bottom sheets, floating panels
shadow-xl   → full-page overlays, toasts
```

**Motion:**
```
duration-150 ease   → hover bg/color changes, toggles
duration-200 ease   → dropdowns opening, cards appearing
duration-300 ease   → modals, drawers, page transitions
```

**Rules:**
- ❌ NEVER square-cornered cards — minimum `rounded-lg`
- ❌ NEVER border AND shadow on same element — pick one
- ❌ NEVER animate `width` or `height` — use `transform` or `max-height`
- ❌ NEVER animations over 300ms
- ✅ ALWAYS add `transition: background-color 200ms ease, color 200ms ease` on body (already in globals.css)
- ✅ ALWAYS `shadow-sm` on cards, `hover:shadow-md transition-shadow duration-150` on interactive cards
- ✅ ALWAYS wrap keyframes in `@media (prefers-reduced-motion: reduce)`

---

## §10. Components — import from `@/design-system` ONLY

**Available components:**
```
Button          → all CTAs: Book Now, Confirm, Cancel, Accept, Reject
ThemeToggle     → light/dark switch — place in every portal navbar
Avatar          → profile photos with fallback initials
Card            → booking cards, provider cards, vehicle cards
Input           → all text inputs, textareas, search fields
Select          → dropdowns: city, vehicle type, service category
DatePicker      → booking calendar with blocked-date support
TimePicker      → time slot selector with booked-slot greying
Badge           → booking status, role badges, count badges
StatusStepper   → booking progress tracker (key component)
Modal           → confirmations, reject dialogs, quote responses
Drawer          → mobile side panels, filter drawers
Toast           → async feedback: booking confirmed, payment failed
Skeleton        → loading states for booking lists, provider cards
Table           → admin tables: bookings, providers, invoices
Tabs            → Customer: Active/Past; Provider: Bookings/Quotes
EmptyState      → no bookings, no vehicles, no results
FileUpload      → photo attachment for custom quote requests
StarRating      → review submission and display
```

**Skeleton in dark mode:**
```tsx
// Skeleton uses bg-surface-subtle — automatically correct in both themes
// DO NOT hardcode bg-gray-200 for skeleton — use bg-surface-subtle animate-pulse
<div className="bg-surface-subtle animate-pulse rounded-lg h-24 w-full" />
```

**Toast durations:**
```
success → 3000ms
error   → 5000ms
warning → 4000ms
info    → 3000ms
Position: top-right desktop, top-center mobile
```

**Component rules:**
- ❌ NEVER create local Button, Input, Card, Badge in a feature module
- ❌ NEVER import from `@/components/ui/*` — use `@/design-system`
- ❌ NEVER use `bg-white`, `bg-gray-50`, `text-gray-900` etc. in feature components
- ❌ NEVER use `dark:` prefix directly in feature components — theme is handled by CSS variables
- ❌ NEVER render null/empty div for zero-content — use `<EmptyState>`
- ❌ NEVER spinner for loading lists — use `<Skeleton>`
- ❌ NEVER destructive action without `<Modal>` confirmation
- ✅ ALWAYS `<ThemeToggle>` in every portal's navbar
- ✅ ALWAYS use semantic color tokens (`bg-surface`, `text-content-body`, etc.)
- ✅ ALWAYS use `<StatusBadge>` for booking status
- ✅ ALWAYS every async list has a skeleton loading state

---

## §11. Layout — Multi-Portal Structure

```tsx
<CustomerLayout>   // max-w-4xl, left nav desktop, bottom nav mobile
<ProviderLayout>   // full-width dashboard, sidebar nav (240px)
<DriverLayout>     // mobile-first, max-w-lg centered
<AdminLayout>      // full-width, sidebar nav (260px), data-dense
```

Each layout shell must:
- Apply `bg-surface-page min-h-screen` to the outermost wrapper
- Render `<ThemeToggle />` in the top navbar
- Apply `bg-surface` to the sidebar

```tsx
// Layout shell pattern
<div className="bg-surface-page min-h-screen">
  <nav className="bg-surface border-b border-border px-4 py-3 flex items-center justify-between">
    <Logo />
    <div className="flex items-center gap-2">
      {/* nav items */}
      <ThemeToggle />
    </div>
  </nav>
  <main className="max-w-4xl mx-auto px-4 md:px-6 py-6">
    {children}
  </main>
</div>
```

**Layout rules:**
- ❌ NEVER hardcode `bg-white` or `bg-gray-50` on layout shells — use `bg-surface` / `bg-surface-page`
- ✅ ALWAYS admin tables: `overflow-x-auto` on mobile
- ✅ ALWAYS mobile bottom nav: `pb-safe`

---

## §12. Form Patterns

```tsx
// Standard form field — dark-mode aware
<div className="space-y-1">
  <label className="text-sm font-medium text-content-body">
    Service Type <span className="text-error">*</span>
  </label>
  <Input placeholder="Select service..." />
  {error && <p className="text-xs text-error">{error}</p>}
</div>

// Form section
<div className="space-y-4">
  <h3 className="text-lg font-semibold text-content-heading border-b border-border pb-2">
    Vehicle Details
  </h3>
</div>
```

**Form rules:**
- ✅ Required fields marked `*` in `text-error`
- ✅ Validation errors: `text-xs text-error` below field
- ✅ Disabled fields: `opacity-50 cursor-not-allowed bg-surface-subtle`
- ✅ Multi-step form: step indicator at top (Step 1 of 4)
- ✅ Prices: `₹1,299` with ₹ symbol, Indian comma formatting
- ✅ Dates: Indian format `04 Mar 2026`

---

## §13. Accessibility

- ✅ All interactive elements: `focus-visible:ring-2 focus-visible:ring-brand focus-visible:ring-offset-2 focus-visible:ring-offset-surface outline-none`
- ✅ `ThemeToggle`: `aria-label` switches between "Switch to light mode" / "Switch to dark mode"
- ✅ Icon-only buttons: `aria-label` always required
- ✅ All `<img>`: meaningful alt text
- ✅ Min tap target: `min-h-[44px] min-w-[44px]`
- ✅ Status badges: always color + label text — never color alone
- ✅ Dark mode respects `prefers-color-scheme` on first load

---

## §14. Architecture Enforcer Checklist (UI)

Block any code that has:
- [ ] Raw hex values in JSX/TSX outside `globals.css`
- [ ] Tailwind arbitrary values (`p-[13px]`, `text-[#333]`, `bg-[#1E40AF]`)
- [ ] Imports from `@/components/ui/*` in feature modules
- [ ] Inline `style={{ color/fontSize/padding/margin }}` in feature components
- [ ] `bg-white`, `bg-gray-50`, `text-gray-900` etc. in feature components (must use tokens)
- [ ] `dark:` prefix used directly in feature components (theme handled by CSS variables, not inline dark: classes)
- [ ] `<ThemeToggle />` missing from any portal navbar
- [ ] Booking status displayed without `<StatusBadge>`
- [ ] Async list without `<Skeleton>` loading state
- [ ] Skeleton using `bg-gray-200` instead of `bg-surface-subtle`
- [ ] Destructive action without `<Modal>` confirmation
- [ ] Form field without error state support
- [ ] Interactive element without `transition-colors duration-150`
- [ ] Admin table not wrapped in `overflow-x-auto`
- [ ] Layout shell using `bg-white` instead of `bg-surface-page`
