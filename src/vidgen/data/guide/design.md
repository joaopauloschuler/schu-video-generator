<!-- topic: design (also: visual, backdrop, theme, themes, colors, colours, icons, accessibility) -->
## Visual design

**Theme presets** (`theme: {preset: NAME}`; `vidgen list-themes --swatches themes.png` shows
them side by side). Pick one per video and keep it:

| preset | looks | use it for |
|---|---|---|
| `dark_tech` | dark slate, cyan / amber accents (the default) | technical explainers, software, AI |
| `light_academic` | off-white, ink colours, serif headings | papers, lectures, research results |
| `high_contrast` | black and white, large type | accessibility first, low-vision audiences |
| `warm_editorial` | cream paper, serif headings and quotes | essays, history, storytelling |
| `brand_neutral` | light grey, one blue | company videos: set `colors: {primary: "#..."}` to your brand |
| `soft_pastel` | dusky plum, pastels | friendly tutorials, education for beginners |
| `bold_neon` | violet-black, neon, large type | short social clips, launches |

```yaml
theme:
  preset: brand_neutral
  colors: {primary: "#0B5FFF"}
```

**A picture or a clip behind the content.** `backdrop: assets/city.jpg` at the top of
`video.yaml` puts a picture behind every scene (not `stage`, `card`, `3d`, `space`), shaded with
the theme's background so that text reads; `{path, shade: 0.8, blur: 0, focus: [0.5, 0.5]}` sets
how much (`shade`), a blur and the point kept when it is cropped. A scene changes it (`backdrop:
{shade: 0.9}`, `backdrop: assets/lab.jpg`) or drops it (`backdrop: false`). It can move: a clip
(`{path: assets/city.mp4, start: 3}`) plays muted and loops in every scene, and `motion: drift`
zooms slowly in on a picture. Every frame then differs, so the render takes longer, and lint's
`dead_air` no longer tells you that the content stands still. Choose a calm clip and blur it, or
it draws the eye from the text. Keep `shade` at 0.8 or more and blur a busy picture (`blur: 10`):
small `dim` text is the first to get hard to read, and lint can miss it, so look at the
storyboard.

**Another font.** `vidgen font fetch "Space Grotesk"` puts a font of Google Fonts and its licence in
the project's `fonts/` folder (copy any other font's `.ttf`, `.otf` or `.woff` file there); then name
its family: `theme: {font: "Space Grotesk"}` (or one role: `fonts:
{heading: "Space Grotesk"}`). Every scene, the captions and `web` pages then use it; the steps
are under "Using another font" in `vidgen guide web`. When `vidgen validate` warns `theme font "…"
is not installed`, the family name is misspelt or its file is not there yet.

**Colour roles.** Use the theme's tokens, not hex values, in params: `text` / `dim` for text,
`primary` for the main element, `highlight` for "look here" (one thing per frame), `accent`
for warnings and bad news, `tertiary` for good news, `surface` for panels, `palette` for
series. Meaning never rides on colour alone: `comparison` adds check / cross markers, charts
label their series, `stat` chips carry an arrow. Every preset passes WCAG AA and has a
colour-blind-safe palette (except `dark_tech`'s blue and purple for deuteranopes: pick another
preset if that matters).

**One colour per concept.** Give the few concepts an explainer keeps coming back to a colour of
their own, once, at the top of `video.yaml`; schu-video-generator then draws those words in that colour
wherever they are written (titles, bullets, cards, chart and diagram labels, captions, a
callout naming one, a `line_chart` series named after one) and their TeX parts in equations:

```yaml
terms:
  loss: tertiary
  gradient: "#E07A5F"
  learning rate: {color: secondary, tex: '\eta'}   # also η in equation scenes
```

Whole words, any case, plurals too. At most about 5 colours, each readable on the background
(lint `concept_colors` checks both). Do not colour the same word otherwise in a scene (a
title's `highlight_color`, a series' `color`, an `equation_derivation`'s `colors`, a plotted
function's or area's `color`, a callout's `color`): lint warns. `terms: false` on a scene turns it off there (a recap in plain colours).
Prefer colours the scenes do not use for something else: `accent` is also the default of
tangent lines, number-line jumps, angle marks and the terminal's prompt, and `highlight` is the
spoken word in karaoke captions and the code highlight; `examples/gradient-descent` uses
`primary`, `secondary` and `tertiary`.

**Icons.** 368 line icons in one style, from technology and data to food, home, transport,
sport and places. Find them by concept or thing, best match first:
`vidgen list-icons --search growth`, `vidgen list-icons --category data`, and look at them in
your theme with `vidgen list-icons --search money --sheet icons.png --theme`. Use icons for
categories and steps (`icon_grid`, `bullets` items, `process` stages, `timeline` events), not
as decoration; one icon per idea, the same icon for the same idea across scenes. A project can
add its own SVGs in `assets/icons/`.

**Layout and consistency.** Built-in scenes lay themselves out in named regions (a `header`
band for the title, the `body` below it), adapt to 16:9 and 9:16, and never shrink text below
the readable size (they warn instead: then split the content). So consistency comes from
choices: one preset, the same heading length and style everywhere, the same icon set, the same
transition. Overlays with `reserve: true` shrink every scene's safe area: reserve only what must
stay clear all the time.

**Accessibility.** Lint checks contrast (WCAG AA, 4.5:1) and minimum text size for the output;
keep both clean. Burn in `captions` for social video; the SRT (`<output>.srt`) is always
written for players. `high_contrast` or `scale: large` for audiences that need it.

