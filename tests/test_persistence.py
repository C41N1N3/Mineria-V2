"""
Pure-Python Headless Unit Tests for Mineria World & Player Persistence
Covers WORLD-011, SAVE-001, SAVE-002, SAVE-006, SAVE-007, SAVE-008, and TEST-007.
"""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from mineria.inventory import Inventory, ItemStack
from mineria.persistence import (
    PlayerState,
    SaveCorruptionError,
    WorldMetadata,
    WorldSaveManager,
    backup_path_for,
    load_player_state,
    save_player_state,
)
from mineria.world.chunk_storage import ChunkStore


class TestPersistence(unittest.TestCase):
    def test_01_world_metadata_and_discovery_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            saves_root = Path(tmp)
            mgr_a = WorldSaveManager(saves_root / "alpha")
            mgr_b = WorldSaveManager(saves_root / "beta")

            meta_a = WorldMetadata(
                world_name="Alpha Plains",
                seed=424242,
                time_of_day=0.62,
                spawn_position=(4.0, 12.5, -6.0),
            )
            meta_b = WorldMetadata(
                world_name="Beta Cavern",
                seed=999111,
                time_of_day=0.15,
                spawn_position=(-10.0, 9.5, 18.0),
            )
            mgr_a.save_metadata(meta_a)
            mgr_b.save_metadata(meta_b)

            loaded = mgr_a.load_metadata()
            self.assertEqual(loaded.world_name, "Alpha Plains")
            self.assertEqual(loaded.seed, 424242)
            self.assertAlmostEqual(loaded.time_of_day, 0.62, places=6)
            self.assertEqual(loaded.spawn_position, (4.0, 12.5, -6.0))

            discovered = WorldSaveManager.list_worlds(saves_root)
            self.assertEqual(len(discovered), 2)
            self.assertEqual({m.world_name for _, m in discovered}, {"Alpha Plains", "Beta Cavern"})

    def test_02_chunk_save_and_load_preserves_negative_coords_and_overflow(self):
        with tempfile.TemporaryDirectory() as tmp:
            world_dir = Path(tmp) / "world_one"
            mgr = WorldSaveManager(world_dir)
            src_store = ChunkStore()

            # Positive chunk, negative chunk, and overflow Y outside [-16, 48)
            src_store.set_block(0, 6, 0, "grass")
            src_store.set_block(15, -8, 15, "bedrock")
            src_store.set_block(3, 55, 4, "planks")      # overflow above +47
            src_store.set_block(-1, 5, -1, "diamond_ore")
            src_store.set_block(-17, -20, -3, "gold_ore") # overflow below -16 in chunk (-2, -1)

            meta = WorldMetadata(world_name="Chunk Test", seed=1337)
            written = mgr.save_world(meta, src_store)
            self.assertEqual(written, 3)

            dst_store = ChunkStore()
            loaded_meta, loaded_chunks = mgr.load_world(dst_store)
            self.assertEqual(loaded_meta.seed, 1337)
            self.assertEqual(loaded_chunks, 3)

            self.assertEqual(dst_store.get_block_name(0, 6, 0), "grass")
            self.assertEqual(dst_store.get_block_name(15, -8, 15), "bedrock")
            self.assertEqual(dst_store.get_block_name(3, 55, 4), "planks")
            self.assertEqual(dst_store.get_block_name(-1, 5, -1), "diamond_ore")
            self.assertEqual(dst_store.get_block_name(-17, -20, -3), "gold_ore")
            self.assertIsNone(dst_store.get_block_name(1, 6, 1))

            # Verify sparse vertical bounds were recomputed cleanly
            col_origin = dst_store.get_column(0, 0)
            self.assertIsNotNone(col_origin)
            self.assertEqual(col_origin.non_empty_count, 2)
            self.assertEqual(len(col_origin.overflow), 1)

    def test_03_dirty_chunk_selective_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            mgr = WorldSaveManager(Path(tmp) / "dirty_world")
            store = ChunkStore()
            store.set_block(2, 4, 2, "stone")
            store.set_block(20, 4, 2, "dirt")

            meta = WorldMetadata(world_name="Dirty Test", seed=7)
            written = mgr.save_world(meta, store, dirty_chunks=[(0, 0)])
            self.assertEqual(written, 1)
            self.assertEqual(mgr.list_saved_chunk_coords(), [(0, 0)])

    def test_04_player_state_and_inventory_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            world_dir = Path(tmp) / "player_world"
            inv = Inventory()
            inv.set_slot(0, ItemStack("grass", 42))
            inv.set_slot(3, ItemStack("gel", 120))
            inv.set_slot(12, ItemStack("wooden_sword", 1, metadata={"prefix": "Sharp"}))
            inv.select_slot(3)

            state = PlayerState(
                position=(12.5, 9.5, -4.25),
                rotation_y=135.0,
                camera_pitch=-12.5,
                hp=80,
                max_hp=100,
                defense=6,
                inventory=inv,
            )
            save_player_state(world_dir, state)
            restored = load_player_state(world_dir)

            self.assertEqual(restored.position, (12.5, 9.5, -4.25))
            self.assertAlmostEqual(restored.rotation_y, 135.0)
            self.assertAlmostEqual(restored.camera_pitch, -12.5)
            self.assertEqual(restored.hp, 80)
            self.assertEqual(restored.max_hp, 100)
            self.assertEqual(restored.defense, 6)
            self.assertEqual(restored.inventory.selected_slot, 3)
            self.assertEqual(restored.inventory.get_slot(0), ItemStack("grass", 42))
            self.assertEqual(restored.inventory.get_slot(3), ItemStack("gel", 120))
            self.assertEqual(
                restored.inventory.get_slot(12),
                ItemStack("wooden_sword", 1, metadata={"prefix": "Sharp"}),
            )

    def test_05_atomic_writes_leave_no_temp_files_and_rotate_backups(self):
        with tempfile.TemporaryDirectory() as tmp:
            world_dir = Path(tmp) / "atomic_world"
            mgr = WorldSaveManager(world_dir)

            mgr.save_metadata(WorldMetadata(world_name="V1", seed=100))
            self.assertFalse(backup_path_for(mgr.metadata_path).exists())

            mgr.save_metadata(WorldMetadata(world_name="V2", seed=200))
            self.assertTrue(backup_path_for(mgr.metadata_path).exists())

            # Ensure no leftover .tmp files exist
            tmp_files = list(world_dir.rglob("*.tmp"))
            self.assertEqual(tmp_files, [])

    def test_06_corruption_detection_and_backup_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            world_dir = Path(tmp) / "corrupt_world"
            mgr = WorldSaveManager(world_dir)
            store = ChunkStore()
            store.set_block(1, 2, 3, "stone")

            # Write v1 then v2 so valid .bak files exist for metadata, player, and chunk
            mgr.save_world(WorldMetadata(world_name="Good V1", seed=11), store)
            store.set_block(1, 2, 3, "diamond_ore")
            mgr.save_world(WorldMetadata(world_name="Good V2", seed=22), store)

            p_v1 = PlayerState(position=(1.0, 2.0, 3.0), hp=90)
            p_v2 = PlayerState(position=(4.0, 5.0, 6.0), hp=60)
            save_player_state(world_dir, p_v1)
            save_player_state(world_dir, p_v2)

            # Corrupt all three primary files
            mgr.metadata_path.write_text('{"schema_version": 1, "sha256": "deadbeef", "payload": {}}', encoding="utf-8")
            (world_dir / "player.json").write_bytes(b"{truncated json")
            chunk_file = mgr.chunk_path(0, 0)
            raw_chunk = bytearray(chunk_file.read_bytes())
            raw_chunk[-1] ^= 0xFF
            chunk_file.write_bytes(bytes(raw_chunk))

            # Without fallback, all three must raise SaveCorruptionError
            with self.assertRaises(SaveCorruptionError):
                mgr.load_metadata(fallback_to_backup=False)
            with self.assertRaises(SaveCorruptionError):
                load_player_state(world_dir, fallback_to_backup=False)
            with self.assertRaises(SaveCorruptionError):
                mgr.load_chunk(0, 0, ChunkStore(), fallback_to_backup=False)

            # With fallback, all three recover cleanly from their verified .bak copies
            recovered_store = ChunkStore()
            recovered_meta, count = mgr.load_world(recovered_store, fallback_to_backup=True)
            recovered_player = load_player_state(world_dir, fallback_to_backup=True)

            self.assertEqual(recovered_meta.world_name, "Good V1")
            self.assertEqual(recovered_meta.seed, 11)
            self.assertEqual(count, 1)
            self.assertEqual(recovered_store.get_block_name(1, 2, 3), "stone")
            self.assertEqual(recovered_player.hp, 90)
            self.assertEqual(recovered_player.position, (1.0, 2.0, 3.0))

            # Corrupting backup too must raise SaveCorruptionError
            backup_path_for(mgr.metadata_path).write_bytes(b"corrupt")
            with self.assertRaises(SaveCorruptionError):
                mgr.load_metadata(fallback_to_backup=True)

    def test_07_headless_import_without_graphics_context(self):
        code = (
            "import sys; "
            "import mineria.persistence; "
            "assert 'ursina' not in sys.modules; "
            "assert 'panda3d' not in sys.modules"
        )
        res = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)


if __name__ == "__main__":
    unittest.main()