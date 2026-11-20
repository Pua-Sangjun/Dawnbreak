# DAWN BREAK — Visual Assets

This package contains the first-pass visual assets for the Vue project.

## Structure
- `backgrounds/`: main, dashboard, and analysis backgrounds
- `characters/`: raid boss artwork
- `hud/`: radar and tactical overlay
- `objects/`: energy core and status icon panel
- `intro/`: intro and loading scenes
- `logo/`: editable SVG wordmark

## Integration
Copy the `assets/` directory into the existing Vue project's `public/` directory.
Reference files from Vue templates/CSS using paths such as:
`/assets/backgrounds/background-main.webp`

## Important production notes
- Raster assets were cropped from one generated concept-art sheet. They are individual files, but not independently generated source illustrations.
- Some crops may retain subtle panel styling or artifacts from the concept sheet.
- PNG assets are not guaranteed to have transparent backgrounds.
- The SVG logo is editable vector source and uses system serif/sans-serif fonts.
- Review each asset in the actual UI and adjust `background-position`, `background-size`, and overlays for readability.
