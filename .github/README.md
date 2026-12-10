# 3D Documentary Studio

Procedural Blender scenes for short vertical (9:16) 3D documentary videos, rendered on
GitHub Actions (no local GPU needed).

- `Scripts/lib/studio/` – reusable Blender helpers (geometry, PBR materials, lighting, camera moves, render setup, Poly Haven CC0 texture fetcher)
- `Projects/01_Stepwell/Scripts/` – stepwell scene (`build_scene.py`) and 6 s cutaway shot (`shot02_cutaway.py`)
- `.github/workflows/` – cloud benchmark / render jobs

Textures: Poly Haven (CC0), downloaded at render time.
