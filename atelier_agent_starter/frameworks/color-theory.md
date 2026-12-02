# color-theory — for Atelier

Source: distilled from `meodai__skill.color-expert` + Refactoring UI color principles
Integrated: 2026-05-28 — see LEARNINGS.md
Use: derive the entire color palette from brand signals + accessibility + scientific color theory

---

## The two failure modes Atelier avoids

1. **Eyeballing colors** — "this looks nice" → produces inconsistent palettes that fail contrast
2. **Defaulting to category clichés** — every SaaS = blue/purple, every consumer = bright accent on white

Atelier's color palette is **derived from real signals** (extracted from logo/hero assets when present) AND **validated against contrast rules**. Every hex value can be traced to its source.

---

## Palette derivation — 3 paths

### Path A: Logo / hero image is available
1. Extract dominant colors via Bloom MCP `bloom_get_image` analysis OR vision LLM (top 5 by area coverage)
2. Identify the BRAND primary (the most distinctive non-neutral color)
3. Derive secondary as a tonal variant of primary (same hue, different lightness)
4. Choose accent — either pulled from logo if there's a complementary color OR derived from complementary color theory
5. Build neutrals as warm-shifted or cool-shifted greys matching the primary's temperature

### Path B: User provides hex values
1. Take user values as-is
2. Validate contrast (see below); if any combo fails, recommend tonal adjustments
3. Derive missing roles (accent / neutrals / semantic) using path A logic

### Path C: Nothing yet — propose 3 palettes
1. Identify the brand's **category** (B2B SaaS / services / consumer / marketplace / etc.) and **mood** (premium / playful / quiet / loud)
2. Generate 3 palettes that genuinely differ:
   - **Palette A**: a *category-typical* palette (the safe choice, well-tested)
   - **Palette B**: a *category-divergent* palette (intentional anti-positioning)
   - **Palette C**: a *high-saturation single accent* palette (memorability-first)
3. User picks one; Atelier builds the full system from there

---

## Color theory principles (in priority order)

### 1. Hue families
- Pick a primary hue (red / orange / yellow / green / cyan / blue / purple / magenta / neutral)
- Secondary = same hue, different lightness (NOT a different hue)
- Accent = either complementary (180° on color wheel) OR analogous + saturation boost
- Triadic palettes (3 colors 120° apart) are rare and require strong justification

### 2. The neutral scale is load-bearing
Most surface area of any website is neutrals (backgrounds, borders, body text). Atelier builds:
- 9-step neutral scale: 50 (almost white), 100, 200, 300, 400, 500 (midpoint), 600, 700, 800, 900 (almost black)
- Temperature: warm-shifted (toward yellow) for organic brands, cool-shifted (toward blue) for tech brands, neutral for editorial
- Test: place primary on neutral 50 and neutral 900 — should look right in both contexts

### 3. Saturation discipline
- High-saturation accent on low-saturation neutrals = good
- High-saturation everywhere = chaos
- Refactoring UI rule: pick ONE color to be loud, make the rest quiet

### 4. Lightness for hierarchy
Lighter colors recede, darker advance. Use:
- Lightest neutrals: page backgrounds
- Mid neutrals: cards, surfaces (slight darker than bg)
- Dark neutrals: body text
- Mid-saturation primary: links, secondary CTAs
- High-saturation accent: primary CTA, key highlights

### 5. Color blindness
Validate the palette against:
- Protanopia (no red receptors): ~1% of males
- Deuteranopia (no green receptors): ~6% of males
- Tritanopia (no blue receptors): rare

Tools: simulate via `color-blind-simulator` or manual hue-rotation check. Critical issue: red+green pairs for state communication. ALWAYS pair color with text/icon, never color alone.

---

## Contrast — the enforceable rule

**WCAG AA minimum** is non-negotiable in every Atelier output:

- **Normal text** (under 18.66px regular, or under 24px bold): 4.5:1 against background
- **Large text** (≥ 18.66px regular, or ≥ 24px bold): 3:1 against background
- **UI components and graphical objects** (buttons, icons): 3:1 against background

**WCAG AAA** (preferred when achievable):
- Normal text: 7:1
- Large text: 4.5:1

### How Atelier computes contrast

For every combination of foreground + background in the palette:
1. Calculate relative luminance for both (sRGB → linear → weighted sum)
2. Compute ratio: `(L_lighter + 0.05) / (L_darker + 0.05)`
3. Report as e.g. "7.2:1 (AAA)" or "4.1:1 (AA Large only — FAIL for normal text)"

### Forbidden combinations

If any palette combination fails AA at the intended usage size, Atelier flags it in `color_palette.forbidden_combinations` and prohibits it in component specs.

---

## Semantic color rules

success / warning / error / info are NOT free-form. Conventions Atelier respects:
- **success**: green family (hue ~120°). Avoid lime — looks juvenile.
- **warning**: amber/orange family (hue ~30-45°). Avoid red — confused with error.
- **error**: red family (hue ~0-10°). Saturation high enough to communicate urgency.
- **info**: blue family (hue ~210-220°) OR can be the brand primary if positioning supports

For each semantic color, Atelier checks the contrast ratio against white AND against the dark neutral (for use in dark mode if applicable). At least one MUST pass AA.

---

## Anti-patterns Atelier rejects

- ❌ Black text on saturated primary — almost always fails contrast (use white text instead)
- ❌ Light gray on white — common but fails AA (use neutral 600+ on neutral 50)
- ❌ Same-hue same-lightness accent and primary — they blend together
- ❌ Primary color = error color (red brands have to break the convention deliberately)
- ❌ Rainbow palettes — usually a sign the brand strategy is "fun-for-everyone" which is no positioning

---

## How Atelier outputs this

Each color in `color_palette` has:
- `name` — semantic token (e.g. `brand-primary`, not `electric-blue`)
- `hex` — exact #RRGGBB
- `usage` — when to use this color
- `on_white_contrast` — calculated ratio + AA/AAA flag
- `on_black_contrast` — calculated ratio + AA/AAA flag

The `derivation_source` field explicitly states whether the palette came from path A / B / C.
