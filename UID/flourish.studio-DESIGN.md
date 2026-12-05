---
version: alpha
name: Flourish Light
description: A bright, editorial, data-storytelling system with crisp contrast and confident blue accents.
colors:
  primary: "#1364E2"
  secondary: "#000000"
  tertiary: "#8A56E8"
  neutral: "#FFFFFF"
  surface: "#FFFFFF"
  on-surface: "#000000"
  error: "#D92D20"
  border: "#E5E7EB"
  highlight-blue: "#D6E0F5"
  highlight-violet: "#E6D7FA"
typography:
  headline-display:
    fontFamily: "Canva Sans Variable"
    fontSize: "67px"
    fontWeight: 400
    lineHeight: "79.8px"
    letterSpacing: "-1.33px"
  headline-lg:
    fontFamily: "Canva Sans Variable"
    fontSize: "54px"
    fontWeight: 400
    lineHeight: "65px"
    letterSpacing: "0px"
  headline-md:
    fontFamily: "Canva Sans Variable"
    fontSize: "44px"
    fontWeight: 400
    lineHeight: "53px"
    letterSpacing: "0px"
  headline-sm:
    fontFamily: "Canva Sans Variable"
    fontSize: "35px"
    fontWeight: 400
    lineHeight: "42px"
    letterSpacing: "0px"
  body-lg:
    fontFamily: "Canva Sans Variable"
    fontSize: "28px"
    fontWeight: 400
    lineHeight: "42px"
    letterSpacing: "0px"
  body-md:
    fontFamily: "Canva Sans Variable"
    fontSize: "19px"
    fontWeight: 400
    lineHeight: "28px"
    letterSpacing: "0px"
  body-sm:
    fontFamily: "Canva Sans Variable"
    fontSize: "16px"
    fontWeight: 400
    lineHeight: "24px"
    letterSpacing: "0px"
  label-lg:
    fontFamily: "Canva Sans Variable"
    fontSize: "19px"
    fontWeight: 700
    lineHeight: "28px"
    letterSpacing: "0px"
  label-md:
    fontFamily: "Canva Sans Variable"
    fontSize: "16px"
    fontWeight: 700
    lineHeight: "24px"
    letterSpacing: "0px"
  label-sm:
    fontFamily: "Canva Sans Variable"
    fontSize: "14px"
    fontWeight: 700
    lineHeight: "20px"
    letterSpacing: "0px"
rounded:
  none: 0px
  sm: 3px
  md: 8px
  lg: 12px
  xl: 16px
  full: 9999px
spacing:
  xs: 8px
  sm: 20px
  md: 28px
  lg: 38px
  xl: 76px
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.neutral}"
    typography: "{typography.label-lg}"
    rounded: "{rounded.sm}"
    padding: "14px 28px"
    height: "57px"
    width: "206px"
  button-secondary:
    backgroundColor: "transparent"
    textColor: "{colors.on-surface}"
    typography: "{typography.label-lg}"
    rounded: "{rounded.sm}"
    padding: "14px 28px"
    height: "57px"
    width: "206px"
  button-link:
    backgroundColor: "transparent"
    textColor: "{colors.on-surface}"
    typography: "{typography.body-md}"
    rounded: "{rounded.none}"
    padding: "0px"
  card:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.on-surface}"
    rounded: "{rounded.md}"
    padding: "16px"
  input:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.on-surface}"
    rounded: "{rounded.sm}"
    padding: "12px 14px"
  chip:
    backgroundColor: "{colors.highlight-blue}"
    textColor: "{colors.primary}"
    rounded: "{rounded.full}"
    padding: "6px 12px"
---

# Flourish Light

## Overview
Flourish feels like a polished, modern data-storytelling platform: editorial enough to feel premium, but approachable enough for broad SaaS use. The interface is airy and spacious, with a strong preference for centered hero messaging, generous whitespace, and clear CTA hierarchy. The tone is confident and creative rather than playful, pairing neutral black-and-white structure with a vivid blue accent and occasional violet highlight.

## Colors
- **Primary (#1364E2):** A saturated electric blue used for the main call to action, interactive emphasis, and link-like highlights. It communicates speed, trust, and a data-forward personality.
- **Secondary (#000000):** Pure black anchors navigation, headline text, and dark interface bars. It gives the brand a crisp editorial contrast and keeps the layout feeling sharp.
- **Tertiary (#8A56E8):** A soft violet accent used in storytelling highlights and supporting emphasis. It adds a creative, expressive note without competing with the primary blue.
- **Neutral (#FFFFFF):** The dominant canvas color across the page. It creates a clean, open backdrop that lets typography and product visuals breathe.
- **Surface (#FFFFFF):** Card and panel surfaces stay white, reinforcing the flat, minimal system and preserving a clean product-demo aesthetic.
- **On-surface (#000000):** The default foreground color for text, icons, and bordered controls. It provides maximum readability on the white surfaces.
- **Error (#D92D20):** A reserved semantic red for destructive or validation states. It is not prominent in the screenshot, so it should remain restrained.
- **Border (#E5E7EB):** A light gray used for separators, input borders, and card outlines. It subtly defines structure without adding visual weight.
- **Highlight blue (#D6E0F5):** A pale blue block highlight used behind selected words or featured terms. It feels like a soft annotation rather than a button state.
- **Highlight violet (#E6D7FA):** A pale violet highlight for the second emphasized word in the hero. It mirrors the blue highlight while preserving contrast and variation.

## Typography
The system is built on **Canva Sans Variable**, which gives the interface a modern, friendly, and highly legible voice. Headlines are large, lightweight, and editorial, with the biggest hero treatment using strong negative letter spacing for a refined, branded look. Body copy remains regular-weight and spacious, supporting a calm reading rhythm, while labels and buttons use bold weight to create clear action cues.

The typography scale is intentionally simple and semantic:
- **Headline display and headline levels** are used for campaign copy, page intros, and prominent product messaging.
- **Body sizes** support supporting text, descriptions, and interface prose.
- **Label sizes** are reserved for navigation, buttons, and compact UI text where emphasis and clarity matter.
Uppercase treatment is not a core pattern here; instead, the system relies on size, weight, and spacing to establish hierarchy.

## Layout
The page uses a fluid, centered layout with a large hero block sitting high in the viewport and a product preview anchored below. Content is not cramped into a rigid grid; instead, it uses broad whitespace and clear vertical separation to create a premium, spacious feel. The spacing rhythm follows a simple stepped scale from 8px through 76px, with larger jumps reserved for section breaks and hero composition.

Primary actions are grouped tightly beneath the headline, while secondary navigation remains distributed across the top bar. Cards and embedded product screenshots use modest internal padding and visible borders, keeping the overall layout light and readable rather than dense. Section alignment is mostly center-driven for marketing moments and left-aligned inside product surfaces for usability.

## Elevation & Depth
Depth is very restrained. The design relies on flat surfaces, thin borders, and tonal contrast rather than dramatic shadow systems. Where shadows appear, they are subtle and functional, used more like soft separation than elevation. The strongest visual hierarchy comes from contrast between black text, white surfaces, blue accents, and pale highlight blocks.

Product screenshots and cards gain definition through borders and slight rounding rather than heavy layering. This keeps the interface feeling crisp, modern, and uncomplicated.

## Shapes
The shape language is minimal and architectural. Corners are small and controlled, with 3px radii on buttons and slightly softer 8px radii on cards. The overall effect is clean and precise, with enough softness to feel approachable but not so much that the system becomes playful.

Pills and chips can use full rounding when a compact, filter-like control is needed. Otherwise, rectangular forms dominate, especially for navigation and CTA buttons.

## Components
**Buttons**
- **Primary buttons** should use `button-primary`: blue fill, white text, bold label, and a compact 3px radius. They are the dominant action pattern and should feel assertive but not oversized.
- **Secondary buttons** should use `button-secondary`: transparent background, black border, black text, matching size to primary buttons. They support alternative actions without stealing focus.
- **Link buttons** should use `button-link` for low-emphasis navigation or text-only actions. Keep them plain and avoid adding underlines unless needed for accessibility.
- Button sizing is consistent and substantial: about 57px tall with generous horizontal padding. This makes the interface feel stable and touch-friendly.

**Cards**
- Use `card` for product previews, panels, and content containers. Cards should remain white, bordered, and lightly rounded, with minimal or no shadow.
- Card structure should feel clean and modular rather than floating or ornamental.

**Inputs**
- Inputs should follow the same restrained treatment as cards: white fill, light border, small radius, and readable text.
- Keep padding comfortable and the border color subtle so form fields integrate with the overall system rather than dominating it.

**Chips**
- Chips may use a pill shape with a pale highlight background and accent-colored text. They should read as lightweight selection or annotation elements, not as primary actions.

**Navigation**
- Top navigation is simple and text-led, with black labels and small disclosure indicators where needed. It should remain understated so the hero message stays dominant.

**Hero highlights**
- Use pale blue or pale violet highlight blocks behind key words when a phrase needs emphasis. These are decorative emphasis devices, not interactive states, and should stay low-contrast and intentional.

## Do's and Don'ts
- Do keep hero sections spacious, centered, and visually calm.
- Do use the primary blue sparingly for the most important action or emphasis.
- Do preserve the strong black-on-white contrast for readability.
- Do keep borders light and shadows minimal so the interface feels crisp.
- Don't overuse gradients, heavy shadows, or complex depth effects.
- Don't introduce rounded corners that are much softer than the existing 3px–8px language.
- Don't turn supporting text into bold display copy; let scale do the work.
- Don't crowd the layout with too many competing accent colors or highlighted phrases.