"""
Headless Unit Tests for Compact 16x64x16 Chunk Storage
Imports zero Ursina or Panda3D modules.
"""

import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from mineria.world.chunk_storage import (
    AIR_ID,
    BLOCK_TO_ID,
    CHUNK_HEIGHT,
    CHUNK_MAX_Y,
    CHUNK_MIN_Y,
    CHUNK_VOLUME,
    ChunkColumn,
    ChunkStore,
    ID_TO_BLOCK,
    register_block_id,
)


class TestChunkStorage(unittest.TestCase):
    """Tests compact bytearray column indexing, negative seams, overflow Y, and palette IDs."""

    def test_column_basics_and_vertical_bounds(self):
        col = ChunkColumn(0, 0)
        self.assertEqual(len(col.blocks), CHUNK_VOLUME)
        self.assertEqual(col.non_empty_count, 0)
        self.assertEqual(col.min_y_idx, CHUNK_HEIGHT)
        self.assertEqual(col.max_y_idx, -1)

        stone_id = BLOCK_TO_ID["stone"]
        grass_id = BLOCK_TO_ID["grass"]
        col.set_local(3, -8, 5, stone_id)
        col.set_local(3, 12, 5, grass_id)
        self.assertEqual(col.non_empty_count, 2)
        self.assertEqual(col.min_y_idx, -8 - CHUNK_MIN_Y)
        self.assertEqual(col.max_y_idx, 12 - CHUNK_MIN_Y)
        self.assertEqual(col.get_local(3, -8, 5), stone_id)
        self.assertEqual(col.get_local(3, 12, 5), grass_id)
        self.assertEqual(col.get_local(0, 0, 0), AIR_ID)

        col.delete_local(3, -8, 5)
        self.assertEqual(col.get_local(3, -8, 5), AIR_ID)
        self.assertEqual(col.non_empty_count, 1)
        col.delete_local(3, 12, 5)
        self.assertEqual(col.non_empty_count, 0)
        self.assertEqual(col.min_y_idx, CHUNK_HEIGHT)
        self.assertEqual(col.max_y_idx, -1)

    def test_store_negative_coordinates_and_overflow_y(self):
        store = ChunkStore()
        store.set_block(-1, -8, -16, "bedrock")
        store.set_block(15, 10, 15, "diamond_ore")
        store.set_block(-1, CHUNK_MIN_Y - 4, -1, "stone")
        store.set_block(-1, CHUNK_MAX_Y + 7, -1, "leaves")

        self.assertIn((-1, -1), store.columns)
        self.assertIn((0, 0), store.columns)
        self.assertEqual(store.get_block_name(-1, -8, -16), "bedrock")
        self.assertEqual(store.get_block_name(15, 10, 15), "diamond_ore")
        self.assertEqual(store.get_block_name(-1, -20, -1), "stone")
        self.assertEqual(store.get_block_name(-1, 55, -1), "leaves")

        store.del_block(-1, 55, -1)
        self.assertIsNone(store.get_block_name(-1, 55, -1))
        self.assertEqual(store.get_block_id(-1, 55, -1), AIR_ID)

        store.pop_column(0, 0)
        self.assertIsNone(store.get_column(0, 0))
        self.assertEqual(store.get_block_id(15, 10, 15), AIR_ID)

    def test_dynamic_block_registration_and_headless_import(self):
        bid = register_block_id("custom_test_block")
        self.assertGreater(bid, 0)
        self.assertEqual(BLOCK_TO_ID["custom_test_block"], bid)
        self.assertEqual(ID_TO_BLOCK[bid], "custom_test_block")
        self.assertEqual(register_block_id("custom_test_block"), bid)

        code = (
            "import sys\n"
            "from mineria.world.chunk_storage import ChunkStore\n"
            "assert 'panda3d' not in sys.modules\n"
            "assert 'ursina' not in sys.modules\n"
            "print('STORAGE_HEADLESS_OK')\n"
        )
        res = subprocess.run([sys.executable, "-c", code], cwd=str(REPO_ROOT), capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("STORAGE_HEADLESS_OK", res.stdout)


if __name__ == "__main__":
    unittest.main()
