# Master Prompter — Media Generation Prompt System
*Built 2026-06-01. Verified against the live Higgsfield + Bloom tool schemas (not assumed).*
*Owner-facing rule: **any** request to use Higgsfield or Bloom (or "generate a video/image") runs THROUGH this first.*

---

## 0. Why this exists
Higgsfield and Bloom are only as good as the prompt, and they want **opposite** prompt styles. Sending one raw prompt to both produces mediocre output. The Master Prompter refines the owner's intent once, asks the few questions that actually change the result, then emits a **separate, tool-optimized prompt for each engine** — and never generates until the owner approves.

---

## 1. Trigger & workflow (LOCKED)
**Trigger:** the owner says "use Higgsfield", "use Bloom", "make a video/image", or any media-generation ask.

**Steps — every time:**
0. **TOOL-FIT CHECK (locked 2026-06-02 — the lesson that cost trust).** Before prompting OR generating, ask: *can this tool actually DO this job?* A perfect prompt cannot make a tool do what it isn't built for. Higgsfield / AI video = people, characters, products, dynamic scenes — **NOT faithful website-UI animation** (it warps text/logos, and its NSFW filter can block athletic/body source images outright). For "real websites in motion," the right tool is **scroll screen-recordings of the live site + a real edit**, never AI video. **Pick the tool first; prompt second.** If the tool is wrong, say so and switch — don't burn the owner's time/credits.
1. **INTAKE** — ask the owner the §2 questions (only the ones not already answered). Keep it to one tight round.
2. **REFINE** — turn the answers into a one-paragraph creative brief.
3. **EMIT TWO PROMPTS** — a Higgsfield-style prompt (§3) and a Bloom-style prompt (§4), each in that tool's best style. Show the owner both + the chosen model/aspect/duration.
4. **APPROVE** — the owner edits/approves. **Nothing is generated before this.**
5. **PREFLIGHT COST** — call the tool with `get_cost: true` first; show credits; confirm.
6. **GENERATE → then VERIFY VISUALLY (locked 2026-06-02).** Submit, poll, and **actually view the output before declaring it done** — for video, extract key frames (ffmpeg) and look at them; check fidelity (logo/text crisp? contrast? motion real or flat?). Show the owner a preview. **NEVER call media "done" you haven't seen** (the Northwind reel was declared built while unseen — it was flat + the dark logo was invisible on a dark bg).
7. **NOTE & UPGRADE (every use — locked).** After each generation, record what worked and what didn't (which model/style/phrasing produced good vs weak output) and **sharpen the §3/§4 templates + add a one-line lesson to §7 below.** The Master Prompter must get better every single time it's used, exactly like the agents (Rule 4 self-upgrade).

> The owner can say "just give me the prompts" to stop at step 3.

---

## 2. Intake questions (ask only what's missing)
1. **Asset & platform?** (intro video / portfolio reel / ad / post / image) → sets **aspect ratio**: 9:16 (Reels/Stories/TikTok), 1:1 (feed), 16:9 (YouTube/web), 4:5 (IG feed tall).
2. **What's in it?** the concrete subject/content (e.g. "montage of our 4 live builds").
3. **Brand?** → for Bloom, the `brand_session_id` (Northwind) and whether to pull brand reference images.
4. **Video, image, or both?**
5. **Mood / style?** cinematic · editorial · minimal/Emil-Kowalski · UGC/authentic · bold.
6. **Duration?** (video only — 5s / 8s / 10s; confirm against the model's allowed range).
7. **Text on the media?** logo, tagline, CTA — and exact wording.
8. **References available?** portfolio screen-recordings, brand photos, a look to match.

---

## 3. HIGGSFIELD prompt style (video + image) — RICH, cinematic, motion-led
**Model selection first (call `models_explore` at runtime to confirm; these are the verified defaults):**
- **Video:** `marketing_studio_video` (ads/product/commercial — DEFAULT for marketing) · `seedance_2_0` (reference-driven, strong identity/subject consistency, supports audio via medias) · `kling3_0` (multi-shot, motion transfer, audio) · `higgsfield_preset` + `preset_id` (templated motion — call `presets_show`).
- **Image:** `marketing_studio_image` (ads/product) · `soul_2` (portrait/fashion/UGC/editorial) · `nano_banana_pro` (top quality, 4K, text/diagrams) · `soul_cast` (text-only avatar).

**Prompt structure (video):**
`[Subject + appearance] · [ONE clear action/motion] · [Camera move: slow dolly-in / orbit / pan / push / static] · [Shot: wide / medium / close-up] · [Setting] · [Lighting + mood] · [Style: cinematic / editorial / UGC] · [pacing]`
- **Motion is everything** — name the camera move and one clear action per shot. Vague motion = bad video.
- Aesthetic adjectives ARE wanted here (unlike Bloom). Be filmic.
- Always set `duration` (model range) + `aspect_ratio`.
- Use `medias` with the right `role` (`start_image`/`end_image`) when driving from a reference frame (e.g. a portfolio screenshot → motion).

**Example (Northwind intro reel, 9:16, marketing_studio_video):**
> "Cinematic montage of four premium websites on a sleek laptop and phone, screens glowing in a dark studio. Slow dolly-in on each screen as it scrolls smoothly — a fitness site, a dental clinic, a barbershop, a nonprofit. Crisp editorial lighting, shallow depth of field, confident slow pacing, modern and engineered. End on a clean dark frame for the logo." · aspect 9:16 · ~8s

---

## 4. BLOOM prompt style (image) — LEAN, factual, brand does the styling
**Hard rule (from Bloom's own schema):** *Bloom adds brand styling automatically — **OMIT aesthetic filler** (professional, stunning, sleek, premium, beautiful, high-quality).* Describe only **subject + composition + medium**.
- **Always pass `brand_session_id`** (Northwind). Bloom is brand-aware — that's its whole edge.
- **Use references:** call `bloom_search_user_images` for the brand's library and pass `reference_image_ids` (measurably better output).
- Concrete + factual. State the medium (photograph / 3D render / flat illustration / UI mockup), the composition (angle, framing, focal point), and the subject. No mood adjectives.
- Options: `aspect_ratio`, `model` (fast/standard/**pro** default), `variant_count` 2–5 to explore, `image_size` 2K/4K.

**Example (same brief, for Bloom — note how lean):**
> "A laptop and a phone on a dark desk, four website screens visible, low three-quarter angle, shallow focus on the laptop, photographic." · brand: Northwind · 9:16 · pro · variant_count 3

**Side-by-side — same idea, opposite prompts:**
| | Higgsfield | Bloom |
|---|---|---|
| Length | long, descriptive | short, factual |
| Adjectives | yes (cinematic, glowing, editorial) | **no** (brand applies them) |
| Focus | motion + camera + mood | subject + composition + medium |
| Needs | model + duration + aspect | `brand_session_id` + references |

---

## 5. Cost discipline
- **Always `get_cost: true` first** (both tools support a preflight) → show the owner the credit cost → generate only on confirm.
- Bloom: 2K = 1 credit, 4K = 2 credits, per variant. Higgsfield: varies by model/duration — preflight it.
- Default to `variant_count`/`count` 2–3 to give choices without overspending.

---

## 6. Output the Master Prompter returns (the format)
```
🎬 HIGGSFIELD (video) — model: <model> · aspect: <ar> · ~<n>s
<the rich cinematic prompt>

🖼️ BLOOM (image) — brand: Northwind · model: pro · aspect: <ar> · variants: <n>
<the lean factual prompt>   [+ reference_image_ids if pulled]

Approve / edit? (nothing generates until you say go — then I preflight cost first.)
```

---
*This file is the source of truth. The trigger rule is locked in PROTOCOL.md (MEDIA RULE). Workflow step 7 is mandatory: refine this from EVERY use.*

## 7. Self-upgrade log (append a one-line lesson after every use — newest first)
- **2026-06-01 (Northwind intro — BUILD outcome):** Higgsfield is the WRONG tool for a *faithful website montage*: its image presets are all character/person scenes; `marketing_studio_video` is a UGC ad-template (needs an `ad_reference`, strips url/mode); `seedance_2_0` NSFW-FALSE-FLAGGED a gym site and refused to render. For real-website motion with strict fidelity (logo/UI must not warp), **editor-driven motion (moviepy/ffmpeg on the real screenshots) is the reliable path** — pixel-perfect, no NSFW roulette, fully beat-controllable. Working pipeline: `show_marketing_studio(fetch)` → grab the real desktop/mobile screenshots → `librosa.beat_track` on the user-provided track (MEASURE beats, never assume) → moviepy zoom-punch shots cut on the measured beats + real-logo end-card → deliver CLEAN (no embedded copyrighted audio); the user adds the licensed track in-app and it syncs because every cut sits on a real beat.
- **2026-06-01 (Northwind intro video):** Marketing Studio `marketing_studio_video` makes **one video per webproduct/URL** — for a multi-asset montage, generate per-asset clips and **stitch externally** (moviepy/ffmpeg). `show_marketing_studio(action='fetch')` returns real **desktop+mobile screenshots** (reusable as references). Bold/energetic presets: **Hyper Motion, Wild Card, TV Spot**. **TAILOR THE PROMPT TO EACH ASSET'S CONTEXT** — a montage of different-context assets (gym=explosive · clinic=clean/precise · NGO=warm/human · barbershop=sharp/editorial-luxury) needs a per-asset prompt + context-matched transition, NOT one generic prompt across all. The brand's own vibe drives the cut.
