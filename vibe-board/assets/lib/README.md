# Motion libraries (saved here so the board never depends on outside sites)

- `gsap.min.js`: GSAP 3.15.1, https://gsap.com, under GSAP's standard no-charge license.
- `three-vibe.min.js`: three.js r187, https://threejs.org, MIT license. Only the parts the board uses,
  bundled with esbuild into a global `THREE`.

The page still runs if either file fails to load: slides fall back to the plain CSS animations and the
3D background is skipped.
