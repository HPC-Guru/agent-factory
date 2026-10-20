# Agent Factory — Design System: "The Precision Matrix"

The console follows the owner's brand kit, **The Precision Matrix (Option 01, 2D and 3D)**:
high-end, razor-sharp, kinetic-tech, premium gradient metallic. Agents are assembled on an *AI
assembly line*: fine metallic threads, glowing laser nodes, a cognitive profile. Tokens live in
[`frontend/src/app/globals.css`](../frontend/src/app/globals.css); components never use raw colour values.

## 1. Brand assets

The kit sheets are the source of truth and live in [`docs/brand/`](brand/):
`precision-matrix-kit.jpg` (2D) and `precision-matrix-3d-kit.jpg` (3D).
[`docs/brand/extract_brand_assets.py`](brand/extract_brand_assets.py) cuts the assets out of them,
removes sheet annotations (guides, camera glyphs, dimension labels), and keys the dark background
to transparency. Re-run it whenever a sheet changes.

| File (`frontend/public/brand/`) | From | Use |
| --- | --- | --- |
| `logo-3d.png` | 3D kit · main 3D logo | AF fibre-optic monogram + cognitive profile above the extruded AGENT FACTORY wordmark and AI ASSEMBLY LINE tagline. Sign-in stage. Dark surfaces only. |
| `icon-3d.png` | 3D kit · brandmark icon | Bevelled metal squircle. Sidebar/header mark, favicon (`src/app/icon.png`), Apple touch icon (`src/app/apple-icon.png`). |
| `logo-profile.png` | 2D kit · main logo | Flat thread monogram + profile, for dark surfaces. |
| `lockup-horizontal.png` | 2D kit · responsive sub-mark | Horizontal lockup for dark surfaces (external use). |
| `badge-micro.png` | 2D kit · micro badge | Neural-core badge: the Ready-for-Duty stamp and watermarks. |

Rules from the kit: the artwork is made for dark grounds, so in the light theme it appears only on
the always-dark brand stage (sign-in) or inside its own container (icon, badge). Clear space is 15%
of the mark's height. The header lockup is 32–48px tall (36px icon + live wordmark in the sidebar).
The icon variant is legible down to 16×16.

## 2. Principles

1. **Evidence is the interface.** Citations, verification badges, coverage meters and version
   diffs are first-class UI. Uncertainty is shown, in colour and in words.
2. **Precision, not decoration.** Thin rules, exact alignment, node points only where something
   is live or connected. Violet marks the primary action and the active place.
3. **Calm until something happens.** Motion only on state change: a source arrives, a phase
   completes, an agent reports for duty.
4. **Every state designed.** Loading (shaped skeletons), empty (one next step), error (what
   happened and what to do), partial (flagged, never hidden).

## 3. Colour

Brand palette: **Platinum Silver** `#E2E8F0` · **Electric Violet** `#8B5CF6` · **Ice Blue**
`#38BDF8` · **Deep Obsidian** `#0F172A` · **Charcoal Slate** `#1E293B`.

| Token | Dark — "Obsidian" | Light — "Platinum" | Use |
| --- | --- | --- | --- |
| `--background` | `#1E293B` Charcoal Slate | `#F1F5F9` | page ground |
| `--card` / `--popover` | `#0F172A` Deep Obsidian | `#FFFFFF` | panels: obsidian luxury panels on slate |
| `--sunken` | `#0B1220` | `#E9EEF5` | wells, sidebar |
| `--raised` | `#273449` | `#FFFFFF` | selected segment, active nav |
| `--foreground` | `#E2E8F0` Platinum | `#0F172A` Obsidian | text |
| `--muted-foreground` | `#94A3B8` | `#475569` | secondary text (AA on every surface) |
| `--border` | `#334155` | `#D5DDE8` | hairlines |
| `--signal` | `#8B5CF6` Electric Violet | `#7C3AED` | glows, nodes, meters, active indicators |
| `--primary` | `#7C3AED` | `#7C3AED` | primary buttons and filled badges — white text at 5.7:1 (`#8B5CF6` is 4.2:1, below AA) |
| `--signal-ink` | `#B9A3FB` | `#6D28D9` | violet text on surfaces |
| `--ice` / `--studying` | `#38BDF8` Ice Blue | `#0284C7` / `#075985` | data nodes, research in progress |
| `--verified` | `#34D399` | `#065F46` | supported claims, Ready for Duty, fresh |
| `--contradicted` | `#FB7185` | `#9F1239` | contradicted claims, failures, stale |
| `--unverifiable` | `#FBBF24` | `#92400E` | unverifiable claims, approvals, gaps |
| `--brand-a/b/c` | Platinum → Violet → Ice | Slate → Violet → Sky | the metallic gradient (seal threads, `.metallic`, `.edge-metallic`) |

**Tints.** Status chips use `.tint-*`: the semantic colour as text on a 12–16% wash of itself, always
with a label and an icon, never colour alone.

**Status mapping.** studying → ice (pulsing) · ready → verified · working → violet (pulsing) ·
awaiting approval → amber (pulsing) · paused → muted · failed → contradicted.

**Agent hue.** Each agent has an avatar hue; it tints only that agent's seal core.

## 4. Typography

| Role | Face | Notes |
| --- | --- | --- |
| Display + wordmark | **Montserrat** | the kit's geometric sans (open counterpart of its Proxima Nova). Display 600, −0.025em; wordmark caps +0.16em; tagline caps +0.34em |
| UI | **Plus Jakarta Sans** | body and controls |
| Data + labels | **Martian Mono** | variable width: condensed (87.5%) for ids, citations (`E3`), versions and metrics; extended (112.5%) for eyebrows — the kit's "extended monospace" |

Scale (rem / px): eyebrow 0.625/10 extended mono caps +0.2em · caption 0.75/12 · body-s 0.8125/13 ·
body 0.875/14 · lead 0.9375/15 · h3 1.125/18 · h2 1.5/24 · h1 2.25/36 → 2.5/40 (sm) · hero 2.4–2.6rem.

## 5. Space, shape, depth

- 4px base grid; page gutters 16 / 24 / 40px; max widths 72rem (forms, lists), 90rem (workspaces).
- Radius `--radius: 0.5rem`; cards 12px, chips full, inputs 6px. Brand icon 17% corner radius.
- Depth by tone (sunken → card → raised) plus `.surface`: a 1px inset highlight and a soft
  slate-tinted shadow. `.glow` adds a violet halo for emphasis. `.edge-metallic` draws the
  platinum → violet → ice gradient as a 1px border.
- `.matrix`: an 18px node-dot grid with violet light top-right and ice light bottom-left — used
  behind hero moments (sign-in, empty states, Ready dialog, dossier previews).

## 6. Signature components

- **Agent seal**: the agent's monogram or emblem on a hue-tinted core, inside two metallic thread
  rings with four glowing laser nodes (violet and ice). The rings turn while the agent studies.
- **Ready for Duty**: the seal settles, rings radiate in the agent's hue, then the kit's
  neural-core **micro badge** stamps in with an etched READY FOR DUTY plate (metallic edge, glow).
- **Coverage meter**, **phase rail**, **verification badge + claims panel**, **version history +
  word diff**, **save bar**: as before, recoloured to the matrix palette.
- **Skill card**: origin badge (Generated = violet signal, Imported = amber, Refined = verified
  green), version, title, the folder name in mono violet ink, description, step and source counts,
  and a one-click zip. The whole card is the link; the download button sits above it.
- **Skill files view**: file list (SKILL.md first) beside a mono preview of exactly what installs.
- **Install guide**: tabs for Claude apps, Claude Code, Claude API and other LLMs, shown beside
  every skills grid.
- **Bring your own**: two file inputs and "Analyse files"; the result lists the persona and each
  skill folder, with every automatic repair shown in an amber panel before commissioning.

## 7. Motion — "assemble, settle, stamp"

| Token | Value | Use |
| --- | --- | --- |
| `ease.outExpo` | `cubic-bezier(0.16, 1, 0.3, 1)` | entrances, fills, page transitions |
| `springs.snappy` | stiffness 520, damping 38 | small UI |
| `springs.settle` | stiffness 300, damping 30 | seals and cards |
| `springs.stamp` | stiffness 640, damping 22 | the Ready stamp |

Items rise 8–10px and fade in with a 45ms stagger; new sources slide into the feed; meters fill;
the tab underline glides. The sign-in logo resolves from a soft blur. `prefers-reduced-motion`
removes transforms (opacity only) and collapses CSS animations.

## 8. Theming

Dark ("Obsidian", the brand's home) and light ("Platinum"), or follow the system; stored in
`localStorage` (`af-theme`) and applied by an inline script before first paint, so there is no flash.
The sign-in brand stage is always dark.

## 9. Accessibility (WCAG 2.2 AA)

axe-core audits every screen in both themes in CI (`frontend/e2e/a11y.spec.ts`). Brand colours were
adjusted only where text needs AA: filled buttons use `#7C3AED` instead of `#8B5CF6`, and light-theme
status text uses deeper tones. The logo link's accessible name is its visible wordmark. Keyboard:
skip link, visible focus ring, ⌘K palette, roving-tabindex radio groups, trapped and restored modal
focus. Layouts reflow to 360px.

## 10. Voice

Plain, specific, calm: say what happened and what to do. Product verbs: commission, study, ready
for duty, restore. No exclamation marks.
