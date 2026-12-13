"""
Unit and Integration Tests for Pure CPU Chunk Mesh-Data Builder (MESH-017 / MESH-001)
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md

Mandatory 14 Verification Requirements:
1. Empty chunk returns empty buffers.
2. One isolated block emits six faces.
3. Two adjacent blocks remove their shared faces.
4. A solid 3x3x3 volume emits only exterior faces.
5. A block at a chunk boundary reads neighboring chunk occupancy.
6. Existing grass top, side, and bottom UV mappings remain identical.
7. Existing directional face colors remain identical.
8. Triangle winding remains identical.
9. Negative chunk coordinates work.
10. Missing or unknown block definitions fail clearly or use the approved diagnostic fallback.
11. Output is deterministic for identical input.
12. The builder does not mutate world or chunk input.
13. The builder imports without creating a window or graphics context.
14. The legacy path and extracted path produce equivalent buffers for representative fixed chunks.
"""

import sys
import copy
import subprocess
import unittest
from pathlib import Path

# Ensure repo root is on sys.path
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from mineria.rendering.mesh_builder import (
    build_chunk_mesh_buffers,
    build_chunk_mesh_data,
    build_chunk_mesh_from_storage,
    build_chunk_mesh_greedy,
    FACE_NORMALS,
)
from mineria.world.chunk_storage import ChunkStore
from mineria.blocks.registry import BLOCK_UVS, DEFAULT_BLOCK_UVS, FACE_COLORS


class TestMeshBuilder(unittest.TestCase):
    """Test suite covering the 14 mandatory requirements for MESH-017."""

    def test_01_empty_chunk_returns_empty_buffers(self):
        """1. Empty chunk returns empty buffers."""
        world = {}
        mesh_data = build_chunk_mesh_data(0, 0, world)
        self.assertTrue(mesh_data.is_empty)
        self.assertEqual(len(mesh_data.vertices), 0)
        self.assertEqual(len(mesh_data.triangles), 0)
        self.assertEqual(len(mesh_data.uvs), 0)
        self.assertEqual(len(mesh_data.colors), 0)
        self.assertEqual(len(mesh_data.normals), 0)
        self.assertEqual(mesh_data.visible_face_count, 0)
        self.assertEqual(mesh_data.source_block_count, 0)

        # Also test with empty chunk_blocks explicitly provided
        mesh_data_explicit = build_chunk_mesh_data(0, 0, world, chunk_blocks=set())
        self.assertTrue(mesh_data_explicit.is_empty)
        self.assertEqual(mesh_data_explicit.vertex_count, 0)

    def test_02_one_isolated_block_emits_six_faces(self):
        """2. One isolated block emits six faces."""
        world = {(5, 5, 5): 'stone'}
        mesh_data = build_chunk_mesh_data(0, 0, world, chunk_blocks=[(5, 5, 5)])

        self.assertEqual(mesh_data.source_block_count, 1)
        self.assertEqual(mesh_data.visible_face_count, 6)
        self.assertEqual(len(mesh_data.vertices), 24)   # 6 faces * 4 vertices
        self.assertEqual(len(mesh_data.triangles), 12)  # 6 faces * 2 triangles
        self.assertEqual(len(mesh_data.uvs), 24)
        self.assertEqual(len(mesh_data.colors), 24)
        self.assertEqual(len(mesh_data.normals), 24)

    def test_03_two_adjacent_blocks_remove_shared_faces(self):
        """3. Two adjacent blocks remove their shared faces."""
        world = {
            (0, 0, 0): 'stone',
            (1, 0, 0): 'stone'
        }
        mesh_data = build_chunk_mesh_data(0, 0, world, chunk_blocks=[(0, 0, 0), (1, 0, 0)])

        self.assertEqual(mesh_data.source_block_count, 2)
        # Each block exposes 5 faces, shared +X/-X faces are removed
        self.assertEqual(mesh_data.visible_face_count, 10)
        self.assertEqual(len(mesh_data.vertices), 40)
        self.assertEqual(len(mesh_data.triangles), 20)

    def test_04_solid_3x3x3_volume_emits_only_exterior_faces(self):
        """4. A solid 3x3x3 volume emits only exterior faces."""
        world = {
            (x, y, z): 'stone'
            for x in range(3)
            for y in range(3)
            for z in range(3)
        }
        mesh_data = build_chunk_mesh_data(0, 0, world)

        self.assertEqual(mesh_data.source_block_count, 27)
        # 6 exterior faces on a 3x3 cube = 6 * 9 = 54 faces
        self.assertEqual(mesh_data.visible_face_count, 54)
        self.assertEqual(len(mesh_data.vertices), 216)   # 54 * 4
        self.assertEqual(len(mesh_data.triangles), 108)  # 54 * 2

    def test_05_boundary_block_reads_neighboring_chunk_occupancy(self):
        """5. A block at a chunk boundary reads neighboring chunk occupancy."""
        # Chunk (0, 0) spans x: [0, 16), z: [0, 16)
        # Place a block at the right boundary (15, 0, 0)
        world_isolated = {(15, 0, 0): 'stone'}
        mesh_isolated = build_chunk_mesh_data(0, 0, world_isolated, chunk_blocks=[(15, 0, 0)])
        self.assertEqual(mesh_isolated.visible_face_count, 6)

        # Place a neighbor in Chunk (1, 0) at (16, 0, 0)
        world_with_neighbor = {
            (15, 0, 0): 'stone',
            (16, 0, 0): 'stone'
        }
        mesh_culled = build_chunk_mesh_data(0, 0, world_with_neighbor, chunk_blocks=[(15, 0, 0)])
        # The right face (+X) should be culled across chunk boundary
        self.assertEqual(mesh_culled.visible_face_count, 5)

        # Verify negative boundary: (0, 0, 0) in Chunk (0,0) with neighbor (-1, 0, 0) in Chunk (-1,0)
        world_neg = {
            (0, 0, 0): 'stone',
            (-1, 0, 0): 'stone'
        }
        mesh_neg = build_chunk_mesh_data(0, 0, world_neg, chunk_blocks=[(0, 0, 0)])
        self.assertEqual(mesh_neg.visible_face_count, 5)

    def test_06_grass_uv_mappings_remain_identical(self):
        """6. Existing grass top, side, and bottom UV mappings remain identical."""
        world = {(0, 0, 0): 'grass'}
        mesh_data = build_chunk_mesh_data(0, 0, world)

        # Top face UVs (indices 0..3)
        top_uvs = mesh_data.uvs[0:4]
        expected_top = tuple((u.x, u.y) for u in BLOCK_UVS['grass']['top'])
        self.assertEqual(top_uvs, expected_top)

        # Bottom face UVs (indices 4..7)
        bot_uvs = mesh_data.uvs[4:8]
        expected_bot = tuple((u.x, u.y) for u in BLOCK_UVS['grass']['bottom'])
        self.assertEqual(bot_uvs, expected_bot)

        # Side face UVs (Left face, indices 8..11)
        side_uvs = mesh_data.uvs[8:12]
        expected_side = tuple((u.x, u.y) for u in BLOCK_UVS['grass']['side'])
        self.assertEqual(side_uvs, expected_side)

    def test_07_directional_face_colors_remain_identical(self):
        """7. Existing directional face colors remain identical."""
        world = {(0, 0, 0): 'stone'}
        mesh_data = build_chunk_mesh_data(0, 0, world)

        # Top face (+Y): 100% brightness
        top_colors = mesh_data.colors[0:4]
        for c in top_colors:
            self.assertAlmostEqual(c[0], 1.0, places=3)
            self.assertAlmostEqual(c[1], 1.0, places=3)
            self.assertAlmostEqual(c[2], 1.0, places=3)
            self.assertAlmostEqual(c[3], 1.0, places=3)

        # Bottom face (-Y): 55% brightness
        bot_colors = mesh_data.colors[4:8]
        for c in bot_colors:
            self.assertAlmostEqual(c[0], 0.55, places=3)
            self.assertAlmostEqual(c[1], 0.55, places=3)
            self.assertAlmostEqual(c[2], 0.55, places=3)

        # Side X faces (Left / Right): 72% brightness
        left_colors = mesh_data.colors[8:12]
        for c in left_colors:
            self.assertAlmostEqual(c[0], 0.72, places=3)
            self.assertAlmostEqual(c[1], 0.72, places=3)
            self.assertAlmostEqual(c[2], 0.72, places=3)

        # Side Z faces (Front / Back): 85% brightness
        front_colors = mesh_data.colors[16:20]
        for c in front_colors:
            self.assertAlmostEqual(c[0], 0.85, places=3)
            self.assertAlmostEqual(c[1], 0.85, places=3)
            self.assertAlmostEqual(c[2], 0.85, places=3)

    def test_08_triangle_winding_remains_identical(self):
        """8. Triangle winding remains identical (canonical quad triangulation and outward orientation)."""
        world = {(0, 0, 0): 'stone'}
        mesh_data = build_chunk_mesh_data(0, 0, world)

        face_names = ['top', 'bottom', 'left', 'right', 'front', 'back']
        # For every face quad, verify canonical triangulation and outward winding
        for f in range(6):
            base = f * 4
            t1 = mesh_data.triangles[f * 2]
            t2 = mesh_data.triangles[f * 2 + 1]

            # 1. Triangle indices must follow canonical (base, base+1, base+2) and (base, base+2, base+3)
            self.assertEqual(t1, (base, base + 1, base + 2))
            self.assertEqual(t2, (base, base + 2, base + 3))

            # 2. Verify outward normal consistency for both triangles
            v0 = mesh_data.vertices[t1[0]]
            v1 = mesh_data.vertices[t1[1]]
            v2 = mesh_data.vertices[t1[2]]
            v3 = mesh_data.vertices[t2[2]]

            # e2 = (v2 - v0), e1 = (v1 - v0)
            e1 = (v1[0] - v0[0], v1[1] - v0[1], v1[2] - v0[2])
            e2 = (v2[0] - v0[0], v2[1] - v0[1], v2[2] - v0[2])
            # Triangle 1 normal via cross product e2 x e1
            cross1 = (
                e2[1] * e1[2] - e2[2] * e1[1],
                e2[2] * e1[0] - e2[0] * e1[2],
                e2[0] * e1[1] - e2[1] * e1[0]
            )
            expected_n = FACE_NORMALS[face_names[f]]
            dot1 = cross1[0] * expected_n[0] + cross1[1] * expected_n[1] + cross1[2] * expected_n[2]
            self.assertAlmostEqual(dot1, 1.0, places=3, msg=f"Face {face_names[f]} tri 1 winding not outward!")

            # Triangle 2 normal via cross product (v3 - v0) x (v2 - v0)
            e3 = (v3[0] - v0[0], v3[1] - v0[1], v3[2] - v0[2])
            cross2 = (
                e3[1] * e2[2] - e3[2] * e2[1],
                e3[2] * e2[0] - e3[0] * e2[2],
                e3[0] * e2[1] - e3[1] * e2[0]
            )
            dot2 = cross2[0] * expected_n[0] + cross2[1] * expected_n[1] + cross2[2] * expected_n[2]
            self.assertAlmostEqual(dot2, 1.0, places=3, msg=f"Face {face_names[f]} tri 2 winding not outward!")


    def test_09_negative_chunk_coordinates_work(self):
        """9. Negative chunk coordinates work."""
        # Chunk (-1, -1) spans x: [-16, 0), z: [-16, 0)
        cx, cz = -1, -1
        world = {
            (-5, 3, -10): 'stone',
            (-6, 3, -10): 'dirt'
        }
        mesh_data = build_chunk_mesh_data(cx, cz, world)

        self.assertEqual(mesh_data.source_block_count, 2)
        # Adjacent blocks along X axis share faces
        self.assertEqual(mesh_data.visible_face_count, 10)
        # Verify vertex coordinates reside in negative space
        for vx, vy, vz in mesh_data.vertices:
            self.assertTrue(-16.5 <= vx <= 0.5)
            self.assertTrue(-16.5 <= vz <= 0.5)

    def test_10_missing_or_unknown_block_fallback(self):
        """10. Missing or unknown block definitions fail clearly or use approved diagnostic fallback."""
        world = {(0, 0, 0): 'non_existent_magic_ore'}
        # Should gracefully fall back to DEFAULT_BLOCK_UVS ('stone')
        mesh_data = build_chunk_mesh_data(0, 0, world)
        self.assertEqual(mesh_data.visible_face_count, 6)
        expected_stone_top = tuple((u.x, u.y) for u in DEFAULT_BLOCK_UVS['top'])
        self.assertEqual(mesh_data.uvs[0:4], expected_stone_top)

    def test_11_output_is_deterministic(self):
        """11. Output is deterministic for identical input (entire ChunkMeshData object comparison)."""
        coords = [(x, y, z) for x in range(4) for y in range(4) for z in range(4)]
        world = {c: ('grass' if c[1] == 3 else 'stone') for c in coords}

        # Build multiple times with scrambled input orders
        import random
        run_results = []
        for seed in [42, 1337, 9999]:
            r = random.Random(seed)
            shuffled_coords = list(coords)
            r.shuffle(shuffled_coords)
            data = build_chunk_mesh_data(0, 0, world, chunk_blocks=shuffled_coords, deterministic_sort=True)
            run_results.append(data)

        # Entire ChunkMeshData object (all buffers, face counts, block counts) must be strictly identical
        self.assertEqual(run_results[0], run_results[1])
        self.assertEqual(run_results[1], run_results[2])


    def test_12_builder_does_not_mutate_input(self):
        """12. The builder does not mutate world or chunk input."""
        world = {(0, 0, 0): 'stone', (1, 0, 0): 'dirt', (0, 1, 0): 'grass'}
        chunk_blocks = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]

        world_backup = copy.deepcopy(world)
        blocks_backup = copy.deepcopy(chunk_blocks)

        _ = build_chunk_mesh_data(0, 0, world, chunk_blocks=chunk_blocks)

        self.assertEqual(world, world_backup)
        self.assertEqual(chunk_blocks, blocks_backup)

    def test_13_headless_import_without_graphics_context(self):
        """13. The builder imports without creating a window or graphics context."""
        code = (
            "import sys\n"
            "from mineria.rendering.mesh_builder import build_chunk_mesh_data\n"
            "assert 'panda3d' not in sys.modules, 'panda3d imported illegally'\n"
            "assert 'ursina' not in sys.modules, 'ursina imported illegally'\n"
            "print('HEADLESS_IMPORT_OK')\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True
        )
        self.assertEqual(result.returncode, 0, f"Headless import failed: {result.stderr}")
        self.assertIn("HEADLESS_IMPORT_OK", result.stdout)

    def test_14_legacy_path_and_extracted_path_equivalence(self):
        """14. The legacy path and extracted path produce equivalent buffers for representative fixed chunks."""
        # Fixed representative chunk with terrain layers
        world = {}
        for x in range(16):
            for z in range(16):
                world[(x, -8, z)] = 'bedrock'
                for y in range(-7, 0):
                    world[(x, y, z)] = 'stone'
                world[(x, 0, z)] = 'dirt'
                world[(x, 1, z)] = 'grass'
        # Add a small hill
        for x in range(4, 12):
            for z in range(4, 12):
                world[(x, 2, z)] = 'grass'
                world[(x, 1, z)] = 'dirt'

        blocks = sorted(list(world.keys()), key=lambda p: (p[1], p[0], p[2]))

        # Run extracted CPU builder
        extracted_mesh = build_chunk_mesh_data(0, 0, world, chunk_blocks=blocks, deterministic_sort=True)

        # Run legacy meshing algorithm (exact code from legacy Chunk.build_mesh)
        leg_verts = []
        leg_tris = []
        leg_uvs = []
        leg_colors = []
        idx = 0

        for (x, y, z) in blocks:
            b_type = world.get((x, y, z))
            if not b_type:
                continue
            buvs = BLOCK_UVS.get(b_type, DEFAULT_BLOCK_UVS)

            if (x, y + 1, z) not in world:
                leg_verts.extend([(x - 0.5, y + 0.5, z - 0.5), (x + 0.5, y + 0.5, z - 0.5), (x + 0.5, y + 0.5, z + 0.5), (x - 0.5, y + 0.5, z + 0.5)])
                leg_tris.extend([(idx, idx + 1, idx + 2), (idx, idx + 2, idx + 3)])
                leg_uvs.extend([(u.x, u.y) for u in buvs['top']])
                leg_colors.extend([(c.r, c.g, c.b, c.a) for c in FACE_COLORS['top']])
                idx += 4

            if (x, y - 1, z) not in world:
                leg_verts.extend([(x - 0.5, y - 0.5, z + 0.5), (x + 0.5, y - 0.5, z + 0.5), (x + 0.5, y - 0.5, z - 0.5), (x - 0.5, y - 0.5, z - 0.5)])
                leg_tris.extend([(idx, idx + 1, idx + 2), (idx, idx + 2, idx + 3)])
                leg_uvs.extend([(u.x, u.y) for u in buvs['bottom']])
                leg_colors.extend([(c.r, c.g, c.b, c.a) for c in FACE_COLORS['bottom']])
                idx += 4

            if (x - 1, y, z) not in world:
                leg_verts.extend([(x - 0.5, y - 0.5, z + 0.5), (x - 0.5, y - 0.5, z - 0.5), (x - 0.5, y + 0.5, z - 0.5), (x - 0.5, y + 0.5, z + 0.5)])
                leg_tris.extend([(idx, idx + 1, idx + 2), (idx, idx + 2, idx + 3)])
                leg_uvs.extend([(u.x, u.y) for u in buvs['side']])
                leg_colors.extend([(c.r, c.g, c.b, c.a) for c in FACE_COLORS['side_x']])
                idx += 4

            if (x + 1, y, z) not in world:
                leg_verts.extend([(x + 0.5, y - 0.5, z - 0.5), (x + 0.5, y - 0.5, z + 0.5), (x + 0.5, y + 0.5, z + 0.5), (x + 0.5, y + 0.5, z - 0.5)])
                leg_tris.extend([(idx, idx + 1, idx + 2), (idx, idx + 2, idx + 3)])
                leg_uvs.extend([(u.x, u.y) for u in buvs['side']])
                leg_colors.extend([(c.r, c.g, c.b, c.a) for c in FACE_COLORS['side_x']])
                idx += 4

            if (x, y, z + 1) not in world:
                leg_verts.extend([(x + 0.5, y - 0.5, z + 0.5), (x - 0.5, y - 0.5, z + 0.5), (x - 0.5, y + 0.5, z + 0.5), (x + 0.5, y + 0.5, z + 0.5)])
                leg_tris.extend([(idx, idx + 1, idx + 2), (idx, idx + 2, idx + 3)])
                leg_uvs.extend([(u.x, u.y) for u in buvs['side']])
                leg_colors.extend([(c.r, c.g, c.b, c.a) for c in FACE_COLORS['side_z']])
                idx += 4

            if (x, y, z - 1) not in world:
                leg_verts.extend([(x - 0.5, y - 0.5, z - 0.5), (x + 0.5, y - 0.5, z - 0.5), (x + 0.5, y + 0.5, z - 0.5), (x - 0.5, y + 0.5, z - 0.5)])
                leg_tris.extend([(idx, idx + 1, idx + 2), (idx, idx + 2, idx + 3)])
                leg_uvs.extend([(u.x, u.y) for u in buvs['side']])
                leg_colors.extend([(c.r, c.g, c.b, c.a) for c in FACE_COLORS['side_z']])
                idx += 4

        self.assertEqual(len(extracted_mesh.vertices), len(leg_verts))
        self.assertEqual(len(extracted_mesh.triangles), len(leg_tris))
        self.assertEqual(extracted_mesh.vertices, tuple(leg_verts))
        self.assertEqual(extracted_mesh.triangles, tuple(leg_tris))
        self.assertEqual(extracted_mesh.uvs, tuple(leg_uvs))
        self.assertEqual(extracted_mesh.colors, tuple(leg_colors))

    def test_15_packed_buffer_matches_mesh_data(self):
        """15. Packed GPU vertex buffer matches ChunkMeshData vertices, colors, UVs, and indices."""
        world = {}
        for x in range(16):
            for z in range(16):
                world[(x, -8, z)] = 'bedrock'
                for y in range(-7, 0):
                    world[(x, y, z)] = 'stone'
                world[(x, 0, z)] = 'dirt'
                world[(x, 1, z)] = 'grass'
        for x in range(4, 12):
            for z in range(4, 12):
                world[(x, 2, z)] = 'grass'
                world[(x, 1, z)] = 'dirt'

        blocks = sorted(world.keys(), key=lambda p: (p[1], p[0], p[2]))
        mesh_data = build_chunk_mesh_data(0, 0, world, chunk_blocks=blocks, deterministic_sort=True)
        packed = build_chunk_mesh_buffers(0, 0, world, chunk_blocks=blocks, deterministic_sort=True)

        self.assertEqual(packed.visible_face_count, mesh_data.visible_face_count)
        self.assertEqual(packed.vertex_count, mesh_data.vertex_count)
        self.assertEqual(len(packed.vertex_view), mesh_data.vertex_count)

        vbuf = packed.vertex_buffer
        for i in range(packed.vertex_count):
            off = i * 9
            vx, vy, vz = mesh_data.vertices[i]
            r, g, b, a = mesh_data.colors[i]
            u, v = mesh_data.uvs[i]
            self.assertEqual(packed.vertex_view[i], (vbuf[off], vbuf[off + 1], vbuf[off + 2]))
            self.assertAlmostEqual(vbuf[off], vx, places=5)
            self.assertAlmostEqual(vbuf[off + 1], vy, places=5)
            self.assertAlmostEqual(vbuf[off + 2], vz, places=5)
            self.assertAlmostEqual(vbuf[off + 3], r, places=5)
            self.assertAlmostEqual(vbuf[off + 4], g, places=5)
            self.assertAlmostEqual(vbuf[off + 5], b, places=5)
            self.assertAlmostEqual(vbuf[off + 6], a, places=5)
            self.assertAlmostEqual(vbuf[off + 7], u, places=5)
            self.assertAlmostEqual(vbuf[off + 8], v, places=5)

        expected_flat_indices = [idx for tri in mesh_data.triangles for idx in tri]
        self.assertEqual(list(packed.indices), expected_flat_indices)

        # Regression guard: growing index capacity while an earlier memoryview is alive must not BufferError
        small = build_chunk_mesh_buffers(0, 0, {(0, 0, 0): 'stone'}, chunk_blocks=[(0, 0, 0)])
        held_view = small.indices
        large_world = {(x, y, z): 'stone' for x in range(16) for y in range(20) for z in range(16) if (x + y + z) % 2 == 0}
        large = build_chunk_mesh_buffers(0, 0, large_world)
        self.assertEqual(len(held_view), 6 * 6)
        self.assertGreater(large.visible_face_count, 4096)
        self.assertEqual(len(large.indices), large.visible_face_count * 6)

    def test_16_storage_mesher_matches_mesh_data(self):
        """16. build_chunk_mesh_from_storage matches ChunkMeshData across hills, negative seams, and overflow Y."""
        world = {}
        store = ChunkStore()

        def put(x, y, z, b):
            world[(x, y, z)] = b
            store.set_block(x, y, z, b)

        # (a) Representative 16x16 terrain chunk (0, 0) with hill
        for x in range(16):
            for z in range(16):
                put(x, -8, z, 'bedrock')
                for y in range(-7, 0):
                    put(x, y, z, 'stone')
                put(x, 0, z, 'dirt')
                put(x, 1, z, 'grass')
        for x in range(4, 12):
            for z in range(4, 12):
                put(x, 2, z, 'grass')
                put(x, 1, z, 'dirt')

        # (b) Negative chunk (-1, -1) with seam neighbors in (0, -1) and (-1, 0)
        put(-1, 3, -1, 'stone')
        put(0, 3, -1, 'dirt')
        put(-1, 3, 0, 'grass')
        put(-16, 4, -16, 'wood')

        # (c) Overflow block outside [-16, 48)
        put(5, 55, 5, 'leaves')

        def quads_from_mesh_data(md):
            quads = set()
            for f in range(md.visible_face_count):
                b = f * 4
                quad = tuple(
                    (
                        tuple(round(v, 5) for v in md.vertices[b + k]),
                        tuple(round(c, 5) for c in md.colors[b + k]),
                        tuple(round(u, 5) for u in md.uvs[b + k]),
                    )
                    for k in range(4)
                )
                quads.add(quad)
            return quads

        def quads_from_packed(pk):
            vbuf = pk.vertex_buffer
            quads = set()
            for f in range(pk.visible_face_count):
                b = f * 4
                quad = tuple(
                    (
                        (round(vbuf[(b + k) * 9], 5), round(vbuf[(b + k) * 9 + 1], 5), round(vbuf[(b + k) * 9 + 2], 5)),
                        (round(vbuf[(b + k) * 9 + 3], 5), round(vbuf[(b + k) * 9 + 4], 5), round(vbuf[(b + k) * 9 + 5], 5), round(vbuf[(b + k) * 9 + 6], 5)),
                        (round(vbuf[(b + k) * 9 + 7], 5), round(vbuf[(b + k) * 9 + 8], 5)),
                    )
                    for k in range(4)
                )
                quads.add(quad)
            return quads

        for cx, cz in ((0, 0), (-1, -1), (0, -1), (-1, 0)):
            ref = build_chunk_mesh_data(cx, cz, world, deterministic_sort=True)
            packed = build_chunk_mesh_from_storage(cx, cz, store)
            self.assertEqual(packed.visible_face_count, ref.visible_face_count)
            self.assertEqual(packed.vertex_count, ref.vertex_count)
            self.assertEqual(len(packed.vertex_view), ref.vertex_count)
            self.assertEqual(len(packed.indices), ref.visible_face_count * 6)
            self.assertEqual(quads_from_packed(packed), quads_from_mesh_data(ref))

    def test_17_greedy_mesher_reduces_geometry_and_conserves_area(self):
        """17. Greedy mesher merges coplanar faces, conserves total surface area, and respects block boundaries."""
        # (a) Uniform 3x3x3 stone cube -> 6 merged faces (24 vertices)
        uniform_store = ChunkStore()
        for x in range(3):
            for y in range(3):
                for z in range(3):
                    uniform_store.set_block(x, y, z, 'stone')
        g_uniform = build_chunk_mesh_greedy(0, 0, uniform_store)
        self.assertEqual(g_uniform.visible_face_count, 6)
        self.assertEqual(g_uniform.vertex_count, 24)
        self.assertEqual(len(g_uniform.vertex_view), 24)

        # (b) Checkerboard 3x3x3 stone/dirt -> unmerged 54 faces (216 vertices)
        checker_store = ChunkStore()
        for x in range(3):
            for y in range(3):
                for z in range(3):
                    checker_store.set_block(x, y, z, 'stone' if (x + y + z) % 2 == 0 else 'dirt')
        g_checker = build_chunk_mesh_greedy(0, 0, checker_store)
        self.assertEqual(g_checker.visible_face_count, 54)
        self.assertEqual(g_checker.vertex_count, 216)

        # (c) Representative 16x16 terrain chunk with hill -> large reduction + exact area conservation
        world = {}
        store = ChunkStore()
        for x in range(16):
            for z in range(16):
                for y, b in [(-8, 'bedrock'), *[(yy, 'stone') for yy in range(-7, 0)], (0, 'dirt'), (1, 'grass')]:
                    world[(x, y, z)] = b
                    store.set_block(x, y, z, b)
        for x in range(4, 12):
            for z in range(4, 12):
                world[(x, 2, z)] = 'grass'
                store.set_block(x, 2, z, 'grass')
                world[(x, 1, z)] = 'dirt'
                store.set_block(x, 1, z, 'dirt')

        ref = build_chunk_mesh_data(0, 0, world, deterministic_sort=True)
        greedy = build_chunk_mesh_greedy(0, 0, store)
        self.assertLess(greedy.visible_face_count, ref.visible_face_count // 4)

        # Verify total quad surface area equals unit-quad visible_face_count
        total_area = 0.0
        vv = greedy.vertex_view
        for q in range(greedy.visible_face_count):
            v0, v1, v2 = vv[q * 4], vv[q * 4 + 1], vv[q * 4 + 2]
            e1 = (v1[0] - v0[0], v1[1] - v0[1], v1[2] - v0[2])
            e2 = (v2[0] - v1[0], v2[1] - v1[1], v2[2] - v1[2])
            cx = e1[1] * e2[2] - e1[2] * e2[1]
            cy = e1[2] * e2[0] - e1[0] * e2[2]
            cz = e1[0] * e2[1] - e1[1] * e2[0]
            total_area += (cx * cx + cy * cy + cz * cz) ** 0.5
        self.assertAlmostEqual(total_area, float(ref.visible_face_count), places=4)


if __name__ == '__main__':
    unittest.main()
