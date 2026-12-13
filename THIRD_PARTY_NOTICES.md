# Third-Party Notices

Mineria uses the following open-source Python packages declared in `requirements.txt` (and their transitive runtime libraries):

| Package | License | Role in Mineria |
| :--- | :--- | :--- |
| **Ursina Engine** (`ursina`) | MIT License | Entity/UI framework and mesh/input wrappers |
| **Panda3D** (`panda3d`, via `ursina`) | Modified BSD License | 3D scene graph, OpenGL rendering, `Texture2DArray`, and GLSL shaders |
| **Pillow** (`pillow`, via `ursina`) | MIT-CMU License | Image loading and visual smoke-test screenshot verification |
| **perlin-noise** (`perlin-noise`) | MIT License | Legacy/reference noise dependency retained for `GEN-001` baseline tests |

## Cleanroom Notice
Mineria's source code and `mineria_atlas.png` are independently authored. No decompiled, copyrighted, or third-party game assets or source files are included in this repository.
