"""
Mineria Unified Headless GameSession Facade
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (CORE-003)

Pure-Python runtime orchestrator gluing all Milestone B & Milestone C subsystems
into one clean, deterministic API for Mineria.py (thin Ursina shell) and test.py:
  - ConfigManager / GameConfig + MenuController (Pause/Settings/World-Select)
  - ChunkStore + WorldGenerator + ChunkLifecycleManager + ChunkMeshScheduler
  - LightEngine (BFS sky/torch) + FluidEngine (water/lava) + build_fluid_chunk_mesh
  - DayNightCycle + WeatherSystem + ParticlePool + SoundEventBus
  - SpawnDirector + Mob AI + BossEncounterManager
  - Inventory + EquipmentLoadout + CraftingEngine + MiningSession + LootTables
  - WorldSaveManager + PlayerState + HudViewModel + FrameProfiler
"""

from dataclasses import dataclass
import json
import math
from pathlib import Path
import random
from typing import Callable, Dict, List, Optional, Set, Tuple, Union

from mineria.audio.events import SoundEvent, SoundEventBus
from mineria.blocks.registry import BLOCK_TEXTURES
from mineria.core.config import ConfigManager, GameConfig, _atomic_write_json
from mineria.core.profiler import FrameProfiler
from mineria.crafting.engine import CraftResult, CraftingEngine
from mineria.crafting.recipes import CraftingStation
from mineria.entities.ai import MOB_SPECS, MobState, step_mob_ai
from mineria.entities.attack import AttackCooldown
from mineria.entities.boss import (
    BossEncounterManager,
    BossInstance,
    BossStepResult,
)
from mineria.entities.gear import EquipmentLoadout, get_weapon_spec
from mineria.entities.spawner import SpawnDirector
from mineria.inventory.inventory import Inventory, create_starter_inventory
from mineria.loot.tables import LootContext, mob_loot_table_id, roll_loot_table
from mineria.persistence.player_save import PlayerState, load_player_state, save_player_state
from mineria.persistence.world_save import WorldMetadata, WorldSaveManager
from mineria.rendering.fluid_mesher import build_fluid_chunk_mesh
from mineria.rendering.mesh_builder import PackedChunkMesh
from mineria.rendering.mesh_scheduler import ChunkMeshScheduler, FrameBudgetStats
from mineria.rendering.particles import ParticlePool
from mineria.tools.mining import MiningSession, resolve_mining_drop
from mineria.ui.hud_viewmodel import HudSnapshot, HudViewModel
from mineria.ui.menu_controller import MenuController, MenuScreen, MenuSnapshot
from mineria.world.chunk_storage import ChunkStore
from mineria.world.coordinates import get_chunk_coord
from mineria.world.fluids import FluidEngine, FluidKind, FluidPhysicsSample
from mineria.world.generator import WorldGenerator
from mineria.world.lifecycle import ChunkLifecycleManager
from mineria.world.lighting import LightEngine
from mineria.world.time_cycle import DayNightCycle, TimeSnapshot
from mineria.world.weather import WeatherSnapshot, WeatherSystem

MeshCallback = Callable[[int, int], None]
UnloadCallback = Callable[[int, int], None]

_SUMMON_ITEM_TO_BOSS: Dict[str, str] = {
    "suspicious_lens": "abyssal_watcher",
    "royal_gel_crown": "gelatinous_monarch",
}

_WOOD_BLOCKS = frozenset({"wood", "planks", "crafting_table"})
_DIRT_BLOCKS = frozenset({"dirt", "grass", "sand", "leaves"})


def _break_sound_for_block(block_name: str) -> str:
    if block_name in _WOOD_BLOCKS:
        return "block.break.wood"
    if block_name in _DIRT_BLOCKS:
        return "block.break.dirt"
    return "block.break.stone"


@dataclass(frozen=True, slots=True)
class SessionTickResult:
    """Consolidated per-frame output for the Ursina shell or headless tests."""

    time_snapshot: TimeSnapshot
    hud_snapshot: Optional[HudSnapshot]
    chunk_stats: Optional[FrameBudgetStats]
    spawned_mobs: Tuple[MobState, ...]
    despawned_mob_ids: Tuple[int, ...]
    boss_result: Optional[BossStepResult]
    banners: Tuple[str, ...]
    weather_snapshot: Optional[WeatherSnapshot] = None
    effective_sky_ambient: float = 1.0
    fluid_sample: Optional[FluidPhysicsSample] = None
    dirty_fluid_chunks: Tuple[Tuple[int, int], ...] = ()
    audio_events: Tuple[SoundEvent, ...] = ()
    menu_snapshot: Optional[MenuSnapshot] = None
    particle_count: int = 0
    paused: bool = False


class GameSession:
    """
    Pure-Python headless orchestrator for a single Mineria world session.
    Zero Ursina/Panda3D imports: rendering callbacks are injected per tick.
    """

    def __init__(
        self,
        *,
        world_name: str = "MineriaWorld",
        seed: int = 12345,
        config: Optional[GameConfig] = None,
        config_manager: Optional[ConfigManager] = None,
        inventory: Optional[Inventory] = None,
        equipment: Optional[EquipmentLoadout] = None,
        day_cycle: Optional[DayNightCycle] = None,
        boss_manager: Optional[BossEncounterManager] = None,
        chunk_store: Optional[ChunkStore] = None,
        light_engine: Optional[LightEngine] = None,
        fluid_engine: Optional[FluidEngine] = None,
        weather_system: Optional[WeatherSystem] = None,
        audio_bus: Optional[SoundEventBus] = None,
        menu_controller: Optional[MenuController] = None,
        profiler: Optional[FrameProfiler] = None,
        particle_pool: Optional[ParticlePool] = None,
        player_pos: Optional[Tuple[float, float, float]] = None,
        player_hp: int = 100,
        player_max_hp: int = 100,
        max_active_mobs: int = 12,
        enable_profiler: bool = False,
    ) -> None:
        self.world_name: str = world_name
        self.config_manager: Optional[ConfigManager] = config_manager
        self.config: GameConfig = (
            config
            if config is not None
            else (config_manager.config if config_manager is not None else GameConfig())
        )

        # World, lighting, fluids, weather & chunk streaming
        self.chunk_store: ChunkStore = chunk_store if chunk_store is not None else ChunkStore()
        self.generator: WorldGenerator = WorldGenerator(seed=seed)
        self.lifecycle: ChunkLifecycleManager = ChunkLifecycleManager()
        self.scheduler: ChunkMeshScheduler = ChunkMeshScheduler(
            self.lifecycle,
            render_distance=self.config.render_distance,
            unload_radius=self.config.render_distance + 2,
        )
        self.lighting: LightEngine = (
            light_engine if light_engine is not None else LightEngine(self.chunk_store)
        )
        self.fluids: FluidEngine = (
            fluid_engine if fluid_engine is not None else FluidEngine(self.chunk_store)
        )
        self.day_cycle: DayNightCycle = (
            day_cycle if day_cycle is not None else DayNightCycle(time_of_day=0.25)
        )
        self.weather: WeatherSystem = (
            weather_system if weather_system is not None else WeatherSystem(seed=seed)
        )
        self.particles: ParticlePool = (
            particle_pool if particle_pool is not None else ParticlePool(max_particles=256, seed=seed)
        )

        # Audio, Menu & Telemetry
        self.audio: SoundEventBus = (
            audio_bus if audio_bus is not None else SoundEventBus(seed=seed)
        )
        self.audio.sync_from_config(self.config)
        self.menu: MenuController = (
            menu_controller
            if menu_controller is not None
            else MenuController(
                config_manager,
                initial_screen=MenuScreen.IN_GAME,
                audio_bus=self.audio,
            )
        )
        self.profiler: FrameProfiler = (
            profiler if profiler is not None else FrameProfiler(enabled=enable_profiler)
        )

        # Player state & progression
        self.inventory: Inventory = (
            inventory if inventory is not None else create_starter_inventory()
        )
        self.equipment: EquipmentLoadout = (
            equipment if equipment is not None else EquipmentLoadout()
        )
        self.crafting: CraftingEngine = CraftingEngine()
        self.mining: MiningSession = MiningSession()
        self.attack_cooldown: AttackCooldown = AttackCooldown()

        spawn_y = float(self.generator.get_height(0, 0) + 2)
        self.player_pos: Tuple[float, float, float] = (
            player_pos if player_pos is not None else (0.0, spawn_y, 0.0)
        )
        self.player_rotation_y: float = 0.0
        self.player_camera_pitch: float = 0.0
        self.player_hp: int = int(player_hp)
        self.player_max_hp: int = max(1, int(player_max_hp))

        # Entities & bosses
        self.spawn_director: SpawnDirector = SpawnDirector(
            max_active_mobs=max_active_mobs,
            seed=seed ^ 0x5A17,
        )
        self.mobs: Dict[int, MobState] = {}
        self._next_mob_id: int = 1
        self.boss_manager: BossEncounterManager = (
            boss_manager if boss_manager is not None else BossEncounterManager()
        )

        # Dirty-flagged HUD view-model
        self.hud: HudViewModel = HudViewModel(
            self.inventory,
            equipment=self.equipment,
            config=self.config,
            hp=self.player_hp,
            max_hp=self.player_max_hp,
        )
        self._last_player_chunk: Optional[Tuple[int, int]] = None
        self._dirty_fluid_chunks: Set[Tuple[int, int]] = set()
        self._sim_time: float = 0.0

    @property
    def seed(self) -> int:
        return self.generator.seed

    def is_solid(self, ix: int, iy: int, iz: int) -> bool:
        return self.chunk_store.get_block_id(ix, iy, iz) != 0

    def effective_sky_ambient(self) -> float:
        """Combines DayNightCycle ambient with WeatherSystem darkening & lightning."""
        base = self.day_cycle.snapshot().ambient_light
        return self.weather.effective_sky_ambient(base)

    def set_player_position(
        self,
        x: float,
        y: float,
        z: float,
        *,
        rotation_y: Optional[float] = None,
        camera_pitch: Optional[float] = None,
    ) -> None:
        self.player_pos = (float(x), float(y), float(z))
        if rotation_y is not None:
            self.player_rotation_y = float(rotation_y)
        if camera_pitch is not None:
            self.player_camera_pitch = float(camera_pitch)

    # ------------------------------------------------------------------
    # Voxel Building, Mining & Fluids
    # ------------------------------------------------------------------
    def place_block(self, wx: int, wy: int, wz: int) -> bool:
        """Places the currently selected block from inventory into ChunkStore."""
        if self.chunk_store.get_block_id(wx, wy, wz) != 0:
            return False
        stack = self.inventory.selected_stack
        if stack is None or stack.item_id not in BLOCK_TEXTURES:
            return False
        consumed = self.inventory.consume_selected(1)
        if consumed is None:
            return False
        self.chunk_store.set_block(wx, wy, wz, consumed)
        self.scheduler.notify_block_modified(wx, wy, wz)
        self.lighting.on_block_changed(wx, wy, wz, None, consumed)
        self.fluids.on_solid_block_changed(wx, wy, wz)
        self._dirty_fluid_chunks.add(get_chunk_coord(wx, wz))
        self.audio.emit("block.place", position=(wx + 0.5, wy + 0.5, wz + 0.5))
        return True

    def mine_block(self, wx: int, wy: int, wz: int, dt: float) -> Optional[str]:
        """
        Advances mining progress on (wx, wy, wz) using the selected hotbar tool.
        Returns None while still mining, '' if broken with no drop, or the dropped item_id.
        """
        block_name = self.chunk_store.get_block_name(wx, wy, wz)
        if block_name is None:
            self.mining.reset()
            return None

        sel = self.inventory.selected_stack
        tool_id = sel.item_id if sel is not None else None
        broken, _ = self.mining.tick(dt, (wx, wy, wz), block_name, tool_item_id=tool_id)
        if not broken:
            return None

        self.chunk_store.del_block(wx, wy, wz)
        self.scheduler.notify_block_modified(wx, wy, wz)
        self.lighting.on_block_changed(wx, wy, wz, block_name, None)
        self.fluids.on_solid_block_changed(wx, wy, wz)
        self._dirty_fluid_chunks.add(get_chunk_coord(wx, wz))
        pos = (wx + 0.5, wy + 0.5, wz + 0.5)
        self.particles.emit_block_break(pos)
        self.audio.emit(_break_sound_for_block(block_name), position=pos)

        drop = resolve_mining_drop(block_name, tool_id)
        if drop is not None:
            self.inventory.add_item(drop, 1)
            return drop
        return ""

    def place_fluid(
        self,
        wx: int,
        wy: int,
        wz: int,
        kind: FluidKind = FluidKind.WATER,
    ) -> bool:
        """Places a water or lava source block and marks its chunk for fluid meshing."""
        placed = self.fluids.place_source(wx, wy, wz, kind=kind)
        if placed:
            self._dirty_fluid_chunks.add(get_chunk_coord(wx, wz))
            self.audio.emit("fluid.splash", position=(wx + 0.5, wy + 0.5, wz + 0.5))
        return placed

    def build_fluid_mesh(self, cx: int, cz: int) -> PackedChunkMesh:
        """Builds a transparent PackedChunkMesh for chunk (cx, cz) using live lighting."""
        return build_fluid_chunk_mesh(
            cx,
            cz,
            self.fluids,
            self.chunk_store,
            light_engine=self.lighting,
            sky_ambient=self.effective_sky_ambient(),
        )

    # ------------------------------------------------------------------
    # Crafting & Combat
    # ------------------------------------------------------------------
    def craft(
        self,
        recipe_id: str,
        *,
        station: CraftingStation = CraftingStation.HAND,
        times: int = 1,
    ) -> CraftResult:
        res = self.crafting.craft(self.inventory, recipe_id, station=station, times=times)
        if res.success:
            self.audio.emit("ui.craft")
        return res

    def spawn_mob(self, mob_key: str, x: float, y: float, z: float) -> MobState:
        spec = MOB_SPECS[mob_key]
        eid = self._next_mob_id
        self._next_mob_id += 1
        mob = MobState(eid, spec, x, y, z)
        self.mobs[eid] = mob
        return mob

    def attack_mob(
        self,
        entity_id: int,
        *,
        rng: Optional[random.Random] = None,
    ) -> Tuple[int, bool, Tuple[Tuple[str, int], ...]]:
        """Attacks a mob using the selected weapon's stats, cooldown, and crit chance."""
        mob = self.mobs.get(entity_id)
        if mob is None or not mob.alive:
            return (0, False, ())

        sel = self.inventory.selected_stack
        weapon = get_weapon_spec(sel.item_id if sel is not None else None)
        if not self.attack_cooldown.trigger(weapon.use_time):
            return (0, False, ())

        local_rng = rng if rng is not None else random.Random()
        is_crit = local_rng.random() < weapon.crit_chance
        dx = mob.x - self.player_pos[0]
        dz = mob.z - self.player_pos[2]
        dmg, died = mob.apply_hit(
            weapon.damage,
            dir_x=dx,
            dir_z=dz,
            knockback_strength=weapon.knockback,
            is_crit=is_crit,
        )
        if dmg > 0:
            self.audio.emit(
                "combat.crit" if is_crit else "combat.hit",
                position=(mob.x, mob.y, mob.z),
            )

        drops: Tuple[Tuple[str, int], ...] = ()
        if died:
            table_id = mob_loot_table_id(mob.spec.net_id)
            if table_id is not None:
                ctx = LootContext(
                    progression_flags=frozenset(self.boss_manager.defeated_flags),
                    is_night=self.day_cycle.snapshot().is_night,
                )
                rolled = roll_loot_table(table_id, context=ctx, rng=local_rng)
                drops = tuple((d.item_id, d.count) for d in rolled)
                for item_id, qty in drops:
                    self.inventory.add_item(item_id, qty)
            self.mobs.pop(entity_id, None)

        return (dmg, died, drops)

    def attack_boss(self, *, rng: Optional[random.Random] = None) -> Tuple[int, bool]:
        boss = self.boss_manager.active_boss
        if boss is None or not boss.alive:
            return (0, False)

        sel = self.inventory.selected_stack
        weapon = get_weapon_spec(sel.item_id if sel is not None else None)
        if not self.attack_cooldown.trigger(weapon.use_time):
            return (0, False)

        local_rng = rng if rng is not None else random.Random()
        is_crit = local_rng.random() < weapon.crit_chance
        dmg, died = boss.apply_hit(
            weapon.damage,
            is_crit=is_crit,
            difficulty=self.config.difficulty,
        )
        if dmg > 0:
            self.audio.emit(
                "combat.crit" if is_crit else "combat.hit",
                position=(boss.x, boss.y, boss.z),
            )
        return (dmg, died)

    def use_selected_summon_item(self) -> Tuple[Optional[BossInstance], str]:
        sel = self.inventory.selected_stack
        if sel is None or sel.item_id not in _SUMMON_ITEM_TO_BOSS:
            return (None, "Selected item is not a boss summoning item.")
        boss_id = _SUMMON_ITEM_TO_BOSS[sel.item_id]
        boss, msg = self.boss_manager.summon(
            boss_id,
            self.player_pos,
            is_night=self.day_cycle.snapshot().is_night,
            inventory=self.inventory,
            consume_item=True,
            difficulty=self.config.difficulty,
        )
        if boss is not None:
            self.audio.emit("boss.roar", position=(boss.x, boss.y, boss.z))
        return (boss, msg)

    # ------------------------------------------------------------------
    # Per-Frame Orchestration
    # ------------------------------------------------------------------
    def tick(
        self,
        dt: float,
        *,
        mesh_fn: Optional[MeshCallback] = None,
        unload_fn: Optional[UnloadCallback] = None,
        step_chunks: bool = True,
        max_gen: int = 2,
        max_mesh: int = 4,
        light_budget: int = 512,
        fluid_budget: int = 128,
        rng: Optional[random.Random] = None,
    ) -> SessionTickResult:
        """Advances all simulation subsystems for one frame within configured budgets."""
        dt = max(0.0, min(float(dt), 0.1))

        with self.profiler.frame():
            menu_snap = self.menu.poll_snapshot()
            if self.menu.simulation_paused:
                self.audio.advance_time(dt)
                audio_events = tuple(self.audio.flush())
                return SessionTickResult(
                    time_snapshot=self.day_cycle.snapshot(),
                    hud_snapshot=None,
                    chunk_stats=None,
                    spawned_mobs=(),
                    despawned_mob_ids=(),
                    boss_result=None,
                    banners=(),
                    weather_snapshot=self.weather.snapshot(),
                    effective_sky_ambient=self.effective_sky_ambient(),
                    fluid_sample=None,
                    dirty_fluid_chunks=(),
                    audio_events=audio_events,
                    menu_snapshot=menu_snap,
                    particle_count=len(self.particles),
                    paused=True,
                )

            self._sim_time += dt
            self.attack_cooldown.tick(dt)

            time_snap = self.day_cycle.advance(dt)
            px, py, pz = self.player_pos
            curr_chunk = get_chunk_coord(px, pz)
            banners: List[str] = []

            # 1. Time-sliced BFS Voxel Lighting (propagates before meshing to avoid redundant rebuilds)
            with self.profiler.stage("lighting"):
                _, lit_touched = self.lighting.step(max_nodes=light_budget)
                for coord in lit_touched:
                    if self.lifecycle.get_record(coord) is not None:
                        self.lifecycle.mark_mesh_dirty(coord)
                        self.scheduler.enqueue_mesh(coord)

            # 2. Chunk streaming window + time-sliced generation/meshing
            chunk_stats: Optional[FrameBudgetStats] = None
            with self.profiler.stage("chunks"):
                if step_chunks:
                    if curr_chunk != self._last_player_chunk:
                        self._last_player_chunk = curr_chunk
                        self.scheduler.update_window(
                            curr_chunk[0],
                            curr_chunk[1],
                            render_distance=self.config.render_distance,
                            unload_radius=self.config.render_distance + 2,
                        )

                    def _gen_with_light(cx: int, cz: int) -> None:
                        self.generator.generate_chunk(cx, cz, self.chunk_store)
                        self.lighting.initialize_chunk(cx, cz)

                    def _default_unload(cx: int, cz: int) -> None:
                        if unload_fn is not None:
                            unload_fn(cx, cz)
                        self.chunk_store.pop_column(cx, cz)
                        self.lighting.pop_column(cx, cz)
                        self.fluids.pop_column(cx, cz)
                        self._dirty_fluid_chunks.discard((cx, cz))

                    chunk_stats = self.scheduler.step(
                        curr_chunk[0],
                        curr_chunk[1],
                        generate_fn=_gen_with_light,
                        mesh_fn=mesh_fn if mesh_fn is not None else (lambda cx, cz: None),
                        unload_fn=_default_unload,
                        budget_ms=self.config.mesh_budget_ms,
                        max_gen=max_gen,
                        max_mesh=max_mesh,
                    )

            # 3. Time-sliced Fluid Simulation & Player Physics Sampling
            with self.profiler.stage("fluids"):
                _, fluid_touched = self.fluids.step(dt, max_updates=fluid_budget)
                if fluid_touched:
                    self._dirty_fluid_chunks.update(fluid_touched)
                fluid_sample = self.fluids.sample_physics(px, py, pz)
                dirty_fluid_out = tuple(sorted(self._dirty_fluid_chunks))
                self._dirty_fluid_chunks.clear()

            # 4. Weather & Ambient Particles
            biome_spec = self.generator.get_biome(int(math.floor(px)), int(math.floor(pz)))
            with self.profiler.stage("weather_particles"):
                weather_snap = self.weather.step(dt)
                sky_ambient = self.weather.effective_sky_ambient(time_snap.ambient_light)
                self.particles.emit_weather_ambient(
                    self.player_pos,
                    self.weather,
                    biome_id=biome_spec.biome_id,
                    is_night=time_snap.is_night,
                    dt_s=dt,
                )
                particle_count = self.particles.step(dt, chunk_store=self.chunk_store)

            # 5. Spawning, Mob AI & Active Boss
            spawned: List[MobState] = []
            with self.profiler.stage("entities"):
                req = self.spawn_director.tick(
                    dt,
                    self.player_pos,
                    list(self.mobs.values()),
                    is_night=time_snap.is_night,
                    height_fn=self.generator.get_height,
                    biome_fn=lambda x, z: self.generator.get_biome(x, z).biome_id,
                    difficulty=self.config.difficulty,
                )
                if req is not None:
                    spawned.append(self.spawn_mob(req.mob_key, req.x, req.y, req.z))

                for mob in list(self.mobs.values()):
                    step_mob_ai(
                        mob,
                        px,
                        py,
                        pz,
                        dt,
                        is_night=time_snap.is_night,
                        solid_fn=self.is_solid,
                        rng=rng,
                    )

                despawned_ids = self.spawn_director.collect_despawns(
                    self.player_pos,
                    self.mobs.values(),
                    is_night=time_snap.is_night,
                )
                for eid in despawned_ids:
                    self.mobs.pop(eid, None)

                boss_res = self.boss_manager.step(
                    self.player_pos,
                    dt,
                    is_night=time_snap.is_night,
                    solid_fn=self.is_solid,
                    rng=rng,
                )
                if boss_res is not None:
                    if boss_res.banner_event:
                        banners.append(boss_res.banner_event)
                    for mkey, mx, my, mz in boss_res.minion_spawns:
                        spawned.append(self.spawn_mob(mkey, mx, my, mz))
                    if boss_res.defeated:
                        for item_id, qty in boss_res.loot_drops:
                            self.inventory.add_item(item_id, qty)

            # 6. Spatial Audio Bus & Music Selection
            with self.profiler.stage("audio"):
                self.audio.advance_time(dt)
                yaw_rad = math.radians(self.player_rotation_y)
                fwd = (math.sin(yaw_rad), 0.0, math.cos(yaw_rad))
                self.audio.set_listener(
                    self.player_pos,
                    forward=fwd,
                    submerged=(fluid_sample.in_fluid and fluid_sample.kind == FluidKind.WATER),
                )
                self.audio.select_music_track(
                    is_night=time_snap.is_night,
                    boss_active=self.boss_manager.active_boss is not None,
                )
                audio_events = tuple(self.audio.flush())

            # 7. Dirty-flagged HUD sync
            with self.profiler.stage("hud"):
                self.hud.update_vitals(self.player_hp, self.player_max_hp)
                self.hud.update_position(px, py, pz, biome_spec.display_name)
                self.hud.update_time_label(time_snap.hud_label)
                hud_snap = self.hud.sync()

            return SessionTickResult(
                time_snapshot=time_snap,
                hud_snapshot=hud_snap,
                chunk_stats=chunk_stats,
                spawned_mobs=tuple(spawned),
                despawned_mob_ids=tuple(despawned_ids),
                boss_result=boss_res,
                banners=tuple(banners),
                weather_snapshot=weather_snap,
                effective_sky_ambient=sky_ambient,
                fluid_sample=fluid_sample,
                dirty_fluid_chunks=dirty_fluid_out,
                audio_events=audio_events,
                menu_snapshot=menu_snap,
                particle_count=particle_count,
                paused=False,
            )

    # ------------------------------------------------------------------
    # Save / Load Persistence (SAVE-001, SAVE-002)
    # ------------------------------------------------------------------
    def save(self, world_dir: Union[str, Path], *, save_all_chunks: bool = False) -> int:
        """Persists world metadata, dirty chunks, player state, equipment, boss flags, and weather."""
        wdir = Path(world_dir)
        wsm = WorldSaveManager(wdir)

        meta = WorldMetadata(
            world_name=self.world_name,
            seed=self.generator.seed,
            time_of_day=self.day_cycle.time_of_day,
            spawn_position=self.player_pos,
            generator_version=self.generator.generator_version,
        )
        dirty = None if save_all_chunks else self.lifecycle.dirty_save_chunks()
        saved_chunks = wsm.save_world(meta, self.chunk_store, dirty_chunks=dirty)
        self.lifecycle.clear_save_dirty()

        pstate = PlayerState(
            position=self.player_pos,
            rotation_y=self.player_rotation_y,
            camera_pitch=self.player_camera_pitch,
            hp=self.player_hp,
            max_hp=self.player_max_hp,
            defense=self.equipment.total_defense(),
            inventory=self.inventory,
        )
        save_player_state(wdir, pstate)

        _atomic_write_json(
            wdir / "session_state.json",
            {
                "day_cycle": self.day_cycle.to_dict(),
                "equipment": self.equipment.to_dict(),
                "boss_progression": self.boss_manager.to_dict(),
                "weather": self.weather.to_dict(),
            },
        )
        return saved_chunks

    @classmethod
    def load(
        cls,
        world_dir: Union[str, Path],
        *,
        config: Optional[GameConfig] = None,
        config_manager: Optional[ConfigManager] = None,
    ) -> "GameSession":
        """Restores a complete GameSession from a saved world directory."""
        wdir = Path(world_dir)
        wsm = WorldSaveManager(wdir)
        store = ChunkStore()
        meta, _loaded_count = wsm.load_world(store)
        pstate = load_player_state(wdir)

        session_file = wdir / "session_state.json"
        extra = (
            json.loads(session_file.read_text(encoding="utf-8"))
            if session_file.exists()
            else {}
        )
        day_cycle = (
            DayNightCycle.from_dict(extra["day_cycle"])
            if "day_cycle" in extra
            else DayNightCycle(time_of_day=meta.time_of_day)
        )
        equipment = (
            EquipmentLoadout.from_dict(extra["equipment"])
            if "equipment" in extra
            else EquipmentLoadout()
        )
        boss_mgr = (
            BossEncounterManager.from_dict(extra["boss_progression"])
            if "boss_progression" in extra
            else BossEncounterManager()
        )
        weather_sys = (
            WeatherSystem.from_dict(extra["weather"])
            if "weather" in extra
            else WeatherSystem(seed=meta.seed)
        )

        session = cls(
            world_name=meta.world_name,
            seed=meta.seed,
            config=config,
            config_manager=config_manager,
            inventory=pstate.inventory,
            equipment=equipment,
            day_cycle=day_cycle,
            boss_manager=boss_mgr,
            weather_system=weather_sys,
            chunk_store=store,
            player_pos=pstate.position,
            player_hp=pstate.hp,
            player_max_hp=pstate.max_hp,
        )
        session.player_rotation_y = pstate.rotation_y
        session.player_camera_pitch = pstate.camera_pitch
        for coord in store.columns.keys():
            session.lifecycle.mark_generated(coord, mark_mesh_dirty=True)
            session.lighting.initialize_chunk(coord[0], coord[1])
        return session