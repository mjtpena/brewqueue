# Feature Map: Menu and Owner Portal

## What the user sees
Cafe owners toggle items between Available and Sold out on `/portal`; customers see
updated availability badges immediately on `/menu/two-shots`.

## How to reach it
1. Owner Portal: navigate to `/portal`.
2. Mobile Menu: navigate to `/menu/two-shots`.

## Stable selectors
- Owner Portal container: `data-testid="owner-portal"`
- Menu admin table: `data-testid="menu-admin-table"`
- Mobile menu container: `data-testid="mobile-menu"`
- Item rows use dynamic `mobile-item-<slug>` test IDs (for example `mobile-item-banana-bread`)

## Code
- `web/src/features/menu/ui/OwnerPortal.tsx`
- `web/src/features/menu/ui/MobileMenu.tsx`
- `web/src/features/menu/state/useCafeMenu.ts`
- `api/routes/menu.py`

## Healthy looks like
- Toggling availability advances `updated_at` and reflects on mobile within one poll.
- Zero console errors.
