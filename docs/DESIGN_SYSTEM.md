# Mercek design system (shared specification)

BIST Mercek and ABD Mercek stay separate sites with their own look (master prompt §15: no merge,
no rebuild). This document is the shared contract: the rules both follow, the token names that
mean the same thing on both, and the differences that remain deliberately or are still open.
A copy lives in each repository (`docs/DESIGN_SYSTEM.md`); keep them identical.

## 1. Principles
- Numbers are the content. Tabular numerals (`.num`, mono family) in every column of figures.
- Missing is not zero: a missing value is shown as `—` and never as `0` or `%0`.
- Every figure that could mislead carries its limitation next to it: sample, period, source,
  survivorship, costs (see each page's "Nasıl okunur / sınırlar" box).
- Turkish UI, `tr-TR` number format; English in code and technical docs.
- Accessibility: axe reports 0 violations on every view in light and dark mode, desktop (1440)
  and phone (390); no sideways page scroll at 390 px.

## 2. Number formatting (both sites)
| Kind | Rule | Example |
|---|---|---|
| Decimal | `Intl.NumberFormat('tr-TR')`, comma decimal, dot thousands | `1.234,5` |
| Percent | percent sign first (Turkish usage) | `%12,3` |
| Change | explicit sign: `+` or `−` (U+2212 minus, not a hyphen) | `+%4,1`, `−%2,0` |
| Missing | em dash `—` | `—` |
| Range | en dash between values | `120–180` |
| Money | unit after the value: `TL`, `$`; scale words `mn`, `mr` (BIST), `Mn`, `Mr`, `Tn` (ABD axis) | `433,3 mlr TL`, `9.343 $` |
| Date | `dd.mm.yyyy` in text (`toLocaleDateString('tr-TR')`), ISO in files | `27.11.2026` |
| Statistic | t with two decimals; q `<0,01` below 0.01; significance marked in bold, not colour alone | `t 2,65`, `q <0,01` |

Helpers: BIST `nf`, `sPct`, `pctCell`, `DASH`; ABD `fnum`, `fpct`, `fsign`, `fmoney`.

## 3. Semantic tokens
Each site keeps its palette; components refer to the role, not the hue.

| Role | BIST token | ABD token |
|---|---|---|
| Page background | `--bg` | `--bg` |
| Card / surface | `--surface` | `--surface` |
| Sunken / table head | `--sunk` | `--bg2` |
| Raised | `--raised` | `--raise` |
| Text / secondary / muted | `--ink` / `--ink2` / `--muted` | `--ink` / `--ink2` / `--muted` |
| Rule lines | `--line` | `--line`, `--grid` |
| Brand accent / text on it / soft | `--accent` / `--accent-ink` / `--accent-soft` | `--brand` / `--brand-ink` / `--brand-soft` |
| Gain / loss (text) | `--pos` / `--neg` (green / red) | `--up-t` / `--down-t` (blue / red) |
| Gain / loss (tiles, fills) | `--pos` / `--neg` | `--up-tile` / `--down-tile` |
| Good / bad state | `--good`, `--good-bg` / `--bad`, `--bad-bg` | same names |
| Warning | `--warn-bg`, `--warn-ink` | same names |
| Chart series | `--violet`, `--info`, accent | `--s1` … `--s8`, `--bench` |
| Fonts | `--display`, `--body`, `--mono` | same names |

Dark mode: both sites define the full token set under `:root[data-theme="dark"]`; ABD also follows
`prefers-color-scheme` when the reader has not chosen. Gain/loss is never colour alone: a sign or
an arrow (▲ ▼) is always present.

## 4. Components
- **Tables** (`.ledger` BIST, `table`/`.ftable` ABD): first column left-aligned and sticky, figures
  right-aligned, 6×10 px cells, header on the sunken colour, `white-space: nowrap`. A table wider
  than the screen sits in a scroll region: `div.scroll` with `tabindex="0" role="region"` and a
  unique `aria-label` ("Tablo: …").
- **Charts**: inline SVG, `role="img"` with an `aria-label` that says what is plotted. Growth over
  time on a log scale; zero line dashed; source and period in the caption; legend as text in the
  caption, not colour alone.
- **Risk indicators**: `.risk` (red rule) for a warning that changes the reading of the page,
  `.risk.soft` for limits and method notes; a `pill` (`good` / `mid` / `bad`) for a status word.
- **Data-confidence indicator**: score 0–100 with the reasons as text, same scale on both sites
  (completeness 25, freshness 25, second source 30, internal/accounting consistency 20). Reading:
  80+ reliable, 60–79 check the reasons, below 60 use with care. Never shown without its reasons.
- **Statistical results**: n, t (Newey-West), q (Benjamini–Hochberg), before/from 2025; "keşif"
  pill for exploratory results.
- **Toggles**: `.chip[aria-pressed]` only for real toggles (screen chips); action buttons are
  plain `button.chip` without `aria-pressed`.

## 5. Layout
- Phone first: 390 px without sideways scroll; tap targets at least 32 px.
- Breakpoints today: BIST 640 / 760 / 899 / 1179 px, ABD 640 / 1000 px. Shared targets: 640 px
  (phone), 1000–1180 px (two-column).

## 6. Status of alignment
| Item | State |
|---|---|
| Change sign U+2212 on both sites | Done 2026-12-01 (BIST `sPct` used a hyphen) |
| Missing value `—` on both sites | Done 2026-12-01 (ABD used `–`) |
| Scroll regions with unique labels, axe 0 | Done on every view changed since 2026-11-30 |
| Data-confidence scale and reading | Same on both (BIST `validate-sources.py`, ABD `confidence.py`) |
| Gain colour: BIST green, ABD blue | Deliberate difference (ABD chose blue/red for colour-blind contrast); owner's call to unify |
| Fonts: IBM Plex Sans / Mono on both sites (ABD moved from Space Grotesk / Inter / JetBrains Mono on 2026-12-21) | Carbon basis, section 7 |
| Breakpoints | Open: align on 640 / 1000–1180 when either site's layout is next revised |
| Colour, corners, focus, type: IBM Carbon v11 | Both sites, Kripto and MADP pages 2026-12-21 on the owner's request ("daha profesyonel"), section 7. Brand colour stays per site: BIST Carbon blue, ABD Carbon teal (#007d79 / #3ddbd9) |

## 7. IBM Carbon basis (2026-12-21, owner's request)
Reference: IBM Carbon Design System v11, github.com/carbon-design-system/carbon (Apache 2.0); token
values from the published package `@carbon/themes` 11.88 (`js/generated/themes/white.js`, `g100.js`),
pattern guidance from carbondesignsystem.com (filtering, UI shell left panel). Only values and rules
are used; no Carbon code is vendored.
- **Themes**: light = Carbon `white` (background #ffffff layers on #f4f4f4 page), dark = `g100`
  (#161616 page, #262626 layer, #393939 borders and table head). Text #161616 / #525252 / #6f6f6f
  (light), #f4f4f4 / #c6c6c6 / #a8a8a8 (dark). Accent = Carbon blue (link-primary #0f62fe / #78a9ff),
  focus ring = Carbon focus (#0f62fe / #ffffff). Gains and losses use green 60 / red 60 on white
  (4.5:1) and Carbon's dark-theme success / text-error (#42be65 / #ff8389).
- **Shape**: square corners everywhere; tags and counts are pills (Carbon tag). Shadows only on floating layers
  (menus, tooltips, side panels), as in Carbon.
- **Type**: IBM Plex Sans for headings and body (the condensed face is no longer loaded), Plex Mono
  for figures; headings at weight 600 at most.
- **Filtering** (Carbon filtering pattern): the BIST list's screens sit in their own panel
  (`site/static/filters.js`), categories stacked vertically under headings, each category and each
  filter with one line on what it is for, multiselect checkboxes applied at once, a clear action per
  category and one for all, the closed button shows the number of filters on, selected filters show
  above the list as removable tags. The left panel is navigation only (Carbon: two tiers at most).
- **Section purpose**: on the Kripto page each section starts with one muted line saying what it is for.
- **ABD**: same neutrals, type, corners, pills and focus. The brand accent is Carbon teal 60 / 30 instead of blue
  (links, pressed buttons, charts); gains and losses keep ABD's blue / red. The score map's sequential tint uses
  teal 50 in light (`--seq`) so dark labels keep at least 5.4:1. The TradingView chart loads when scrolled into
  view and says that the browser then connects to TradingView.

Visual changes beyond this table need the owner's review and a `tasarim-elestirmeni` pass
(screenshots in both themes, desktop and phone).
