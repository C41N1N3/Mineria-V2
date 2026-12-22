import sys
from pathlib import Path

# Ensure Mineria-Project root is in sys.path for mineria package resolution
PROJECT_DIR = Path(__file__).resolve().parent
FINALS_DIR = PROJECT_DIR
REPO_ROOT = PROJECT_DIR
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from dataclasses import dataclass
from ursina import *
import random
import math
import time

from mineria.blocks.registry import (
    BLOCK_TEXTURES,
    BLOCK_LIST,
    BLOCK_UVS,
    DEFAULT_BLOCK_UVS,
    FACE_COLORS,
    get_face_uvs,
)
from mineria.world.coordinates import CHUNK_SIZE, get_chunk_coord
from mineria.world.chunk_storage import ChunkStore, BLOCK_TO_ID, WorldView
from mineria.world.noise import FastPerlin2D
from mineria.world.generator import WorldGenerator
from mineria.world.lifecycle import ChunkLifecycleManager
from mineria.world.time_cycle import DayNightCycle
from mineria.entities.spawner import SpawnDirector
from mineria.entities.boss import BossEncounterManager
from mineria.rendering.mesh_scheduler import ChunkMeshScheduler, MeshPriority
from mineria.physics import is_aabb_colliding, should_mob_jump_obstacle, step_voxel_body
from mineria.physics.raycast import voxel_raycast, set_default_world
from mineria.entities.combat import calculate_damage_mitigation, calculate_knockback
from mineria.entities.attack import (
    AttackCooldown,
    InvulnerabilityTracker,
    resolve_attack,
    resolve_weapon_attack,
)
from mineria.entities.gear import DamageType, EquipmentLoadout, get_weapon_spec
from mineria.core.logger import get_logger
from mineria.core.config import ConfigManager
from mineria.core.session import GameSession
from mineria.ui import (
    block_break_sound_id,
    build_boss_render_state,
    build_inventory_panel_rows,
    compute_atmosphere_tint,
    compute_block_break_visual,
)
from mineria.ui.hud_viewmodel import HudViewModel
from mineria.ui.menu_controller import MenuScreen
from mineria.rendering.atlas_shader import create_voxel_tiling_shader, load_atlas_texture_array
from mineria.rendering.mesh_builder import build_chunk_mesh_greedy
from mineria.rendering.fluid_mesher import build_fluid_chunk_mesh, sort_transparent_indices
from mineria.inventory import create_starter_inventory
from mineria.persistence import (
    PlayerState,
    SaveCorruptionError,
    WorldMetadata,
    WorldSaveManager,
    load_player_state,
    save_player_state,
)
from mineria.crafting import CraftingEngine, CraftingStation
from mineria.tools import MiningSession, resolve_mining_drop
from mineria.loot import LootContext, mob_loot_table_id, roll_loot_table

logger = get_logger("engine")

_bootstrapped = False
app = None
atlas = None
chunk_tile_array = None
chunk_tiling_shader = None

def rgb255(r, g, b, a=1.0):
    return color.rgba(r / 255.0, g / 255.0, b / 255.0, a if a <= 1.0 else a / 255.0)

# ---------------------------------------------------------
# 2. Optimized Voxel World & Chunk Engine (Coordinates from mineria.world.coordinates)
# ---------------------------------------------------------
RENDER_DISTANCE = 4     # Dynamic 9x9 chunk world with camera frustum culling

SAVES_ROOT = PROJECT_DIR / "saves"
ACTIVE_WORLD_DIR = SAVES_ROOT / "default"
config_manager = ConfigManager(SAVES_ROOT / "config.json")
game_config = config_manager.load()
save_manager = WorldSaveManager(ACTIVE_WORLD_DIR)

seed_val = random.randint(1000, 99999)
game_session = GameSession(
    world_name="Default World",
    seed=seed_val,
    config_manager=config_manager,
    enable_profiler=game_config.show_debug_hud,
)

# Shared single-source-of-truth subsystem references from GameSession
chunk_store = game_session.chunk_store
world = WorldView(chunk_store)
set_default_world(chunk_store)
chunks = {}
fluid_chunks = {}
generated_chunks = set()
chunk_build_queue = []  # Time-sliced queue for background chunk generation
queued_chunk_set = set()
dirty_chunks = set()

player_inventory = game_session.inventory
selected_block_idx = player_inventory.selected_slot
mining_session = game_session.mining

_ID_GRASS = BLOCK_TO_ID['grass']
_ID_DIRT = BLOCK_TO_ID['dirt']
_ID_BEDROCK = BLOCK_TO_ID['bedrock']
_ID_STONE = BLOCK_TO_ID['stone']
_ID_COAL_ORE = BLOCK_TO_ID['coal_ore']
_ID_IRON_ORE = BLOCK_TO_ID['iron_ore']
_ID_GOLD_ORE = BLOCK_TO_ID['gold_ore']
_ID_DIAMOND_ORE = BLOCK_TO_ID['diamond_ore']
_ID_WOOD = BLOCK_TO_ID['wood']
_ID_LEAVES = BLOCK_TO_ID['leaves']

noise_base = FastPerlin2D(octaves=2, seed=seed_val)
noise_detail = FastPerlin2D(octaves=4, seed=seed_val + 1)
tree_noise = FastPerlin2D(octaves=2, seed=seed_val + 2)
world_generator = game_session.generator
chunk_lifecycle = game_session.lifecycle
mesh_scheduler = game_session.scheduler
light_engine = game_session.lighting
fluid_engine = game_session.fluids
weather_system = game_session.weather
particle_pool = game_session.particles
audio_bus = game_session.audio
menu_controller = game_session.menu
frame_profiler = game_session.profiler

def set_block(x, y, z, block):
    old_block = chunk_store.get_block_name(x, y, z)
    chunk_store.set_block(x, y, z, block)
    dirty_chunks.add(get_chunk_coord(x, z))
    light_engine.on_block_changed(x, y, z, old_block, block)
    light_engine.step(max_nodes=512)
    fluid_engine.on_solid_block_changed(x, y, z)
    mesh_scheduler.notify_block_modified(x, y, z)

def del_block(x, y, z):
    old_block = chunk_store.get_block_name(x, y, z)
    chunk_store.del_block(x, y, z)
    dirty_chunks.add(get_chunk_coord(x, z))
    light_engine.on_block_changed(x, y, z, old_block, None)
    light_engine.step(max_nodes=512)
    fluid_engine.on_solid_block_changed(x, y, z)
    mesh_scheduler.notify_block_modified(x, y, z)

def get_terrain_height(x, z):
    return world_generator.get_height(x, z)

def generate_chunk_data(cx, cz):
    if (cx, cz) in generated_chunks:
        return ()
    generated_chunks.add((cx, cz))
    touched_neighbors = world_generator.generate_chunk(cx, cz, chunk_store)
    light_engine.initialize_chunk(cx, cz)
    return touched_neighbors


def upload_fluid_chunk(cx, cz):
    """Build and upload a transparent fluid mesh for (cx, cz) if any fluid cells exist."""
    coord = (cx, cz)
    packed = build_fluid_chunk_mesh(
        cx,
        cz,
        fluid_engine,
        chunk_store,
        light_engine=light_engine,
        sky_ambient=game_session.effective_sky_ambient(),
    )
    if packed.is_empty:
        old_ent = fluid_chunks.pop(coord, None)
        if old_ent is not None:
            destroy(old_ent)
        return

    cam_pos = (camera.world_position.x, camera.world_position.y, camera.world_position.z) if player is not None else (0.0, 0.0, 0.0)
    indices = sort_transparent_indices(packed, cam_pos)
    new_mesh = Mesh(
        vertices=packed.vertex_view,
        triangles=indices,
        vertex_buffer=packed.vertex_buffer,
        vertex_buffer_length=packed.vertex_count,
        vertex_buffer_format='p3f,c4f,t2f',
        mode='triangle',
        static=True,
    )
    ent = fluid_chunks.get(coord)
    if ent is None:
        ent = Entity(model=new_mesh, double_sided=True)
        ent.set_transparency(True)
        ent.setBin("transparent", 0)
        ent.setDepthWrite(False)
        fluid_chunks[coord] = ent
    else:
        ent.model = new_mesh

# voxel_raycast is imported from mineria.physics.raycast and re-exported above

class Chunk:
    def __init__(self, cx, cz):
        self.cx = cx
        self.cz = cz
        self.entity = Entity(double_sided=False)
        self.entity.set_transparency(False)
        self.entity.collider = None
        self.has_mesh = False
        
    def build_mesh(self):
        """
        Synthesizes chunk mesh via greedy 2D-mask bytearray mesher (MESH-017).
        Emits packed p3f,c4f,t3f buffers tiled via Texture2DArray + GLSL shader,
        modulated by LightEngine sky/torch illumination.
        """
        packed = build_chunk_mesh_greedy(
            self.cx,
            self.cz,
            chunk_store,
            light_engine=light_engine,
            sky_ambient=1.0,
        )
        if not packed.is_empty:
            new_mesh = Mesh(
                vertices=packed.vertex_view,
                triangles=packed.indices,
                vertex_buffer=packed.vertex_buffer,
                vertex_buffer_length=packed.vertex_count,
                vertex_buffer_format='p3f,c4f,t3f',
                mode='triangle',
                static=True,
            )
            self.entity.model = new_mesh
            if chunk_tile_array is not None and chunk_tiling_shader is not None:
                self.entity.clear_texture()
                self.entity.set_texture(chunk_tile_array, 1)
                self.entity.set_shader(chunk_tiling_shader)
                self.entity.set_shader_input(
                    "u_sky_ambient",
                    float(_last_shader_ambient if _last_shader_ambient is not None else 1.0),
                )
            else:
                self.entity.texture = atlas
            self.entity.set_transparency(False)
            self.entity.collider = None
            self.has_mesh = True
        else:
            self.entity.model = None
            self.entity.collider = None
            self.has_mesh = False

    def build_mesh_legacy(self):
        """Characterized baseline chunk mesh synthesis (MESH-001), kept for equivalence verification."""
        verts = []
        tris = []
        uvs = []
        colors = []
        idx = 0
        
        blocks_in_chunk = list(chunk_store.iter_column_coords(self.cx, self.cz))
        if not blocks_in_chunk:
            self.entity.model = None
            self.entity.collider = None
            self.has_mesh = False
            return
            
        for (x, y, z) in blocks_in_chunk:
            b_type = world.get((x, y, z))
            if not b_type:
                continue
                
            buvs = BLOCK_UVS.get(b_type, DEFAULT_BLOCK_UVS)
            
            # Top (+Y) - Normal (0, 1, 0), CCW winding, 100% brightness
            if (x, y + 1, z) not in world:
                verts.extend([
                    Vec3(x - 0.5, y + 0.5, z - 0.5),
                    Vec3(x + 0.5, y + 0.5, z - 0.5),
                    Vec3(x + 0.5, y + 0.5, z + 0.5),
                    Vec3(x - 0.5, y + 0.5, z + 0.5)
                ])
                tris.extend([(idx, idx + 1, idx + 2), (idx, idx + 2, idx + 3)])
                uvs.extend(buvs['top'])
                colors.extend(FACE_COLORS['top'])
                idx += 4
                
            # Bottom (-Y) - Normal (0, -1, 0), CCW winding, 55% brightness
            if (x, y - 1, z) not in world:
                verts.extend([
                    Vec3(x - 0.5, y - 0.5, z + 0.5),
                    Vec3(x + 0.5, y - 0.5, z + 0.5),
                    Vec3(x + 0.5, y - 0.5, z - 0.5),
                    Vec3(x - 0.5, y - 0.5, z - 0.5)
                ])
                tris.extend([(idx, idx + 1, idx + 2), (idx, idx + 2, idx + 3)])
                uvs.extend(buvs['bottom'])
                colors.extend(FACE_COLORS['bottom'])
                idx += 4
                
            # Left (-X): Canonical CCW, 72% brightness
            if (x - 1, y, z) not in world:
                verts.extend([
                    Vec3(x - 0.5, y - 0.5, z + 0.5),
                    Vec3(x - 0.5, y - 0.5, z - 0.5),
                    Vec3(x - 0.5, y + 0.5, z - 0.5),
                    Vec3(x - 0.5, y + 0.5, z + 0.5)
                ])
                tris.extend([(idx, idx + 1, idx + 2), (idx, idx + 2, idx + 3)])
                uvs.extend(buvs['side'])
                colors.extend(FACE_COLORS['side_x'])
                idx += 4
                
            # Right (+X): Canonical CCW, 72% brightness
            if (x + 1, y, z) not in world:
                verts.extend([
                    Vec3(x + 0.5, y - 0.5, z - 0.5),
                    Vec3(x + 0.5, y - 0.5, z + 0.5),
                    Vec3(x + 0.5, y + 0.5, z + 0.5),
                    Vec3(x + 0.5, y + 0.5, z - 0.5)
                ])
                tris.extend([(idx, idx + 1, idx + 2), (idx, idx + 2, idx + 3)])
                uvs.extend(buvs['side'])
                colors.extend(FACE_COLORS['side_x'])
                idx += 4
                
            # Front (+Z): Canonical CCW, 85% brightness
            if (x, y, z + 1) not in world:
                verts.extend([
                    Vec3(x + 0.5, y - 0.5, z + 0.5),
                    Vec3(x - 0.5, y - 0.5, z + 0.5),
                    Vec3(x - 0.5, y + 0.5, z + 0.5),
                    Vec3(x + 0.5, y + 0.5, z + 0.5)
                ])
                tris.extend([(idx, idx + 1, idx + 2), (idx, idx + 2, idx + 3)])
                uvs.extend(buvs['side'])
                colors.extend(FACE_COLORS['side_z'])
                idx += 4
                
            # Back (-Z): Canonical CCW, 85% brightness
            if (x, y, z - 1) not in world:
                verts.extend([
                    Vec3(x - 0.5, y - 0.5, z - 0.5),
                    Vec3(x + 0.5, y - 0.5, z - 0.5),
                    Vec3(x + 0.5, y + 0.5, z - 0.5),
                    Vec3(x - 0.5, y + 0.5, z - 0.5)
                ])
                tris.extend([(idx, idx + 1, idx + 2), (idx, idx + 2, idx + 3)])
                uvs.extend(buvs['side'])
                colors.extend(FACE_COLORS['side_z'])
                idx += 4

        if verts:
            new_mesh = Mesh(vertices=verts, triangles=tris, uvs=uvs, colors=colors, mode='triangle')
            self.entity.model = new_mesh
            self.entity.texture = atlas
            self.entity.set_transparency(False)
            self.entity.collider = None
            self.has_mesh = True
        else:
            self.entity.model = None
            self.entity.collider = None
            self.has_mesh = False

def rebuild_chunks_around(pos):
    """Rebuild only the chunk containing pos and direct seam neighbors upon block edit."""
    global _last_cull_state
    x, y, z = pos
    cx, cz = get_chunk_coord(x, z)
    if (cx, cz) not in chunks:
        chunks[(cx, cz)] = Chunk(cx, cz)
    targets = {(cx, cz)}
    if x % CHUNK_SIZE == 0: targets.add((cx - 1, cz))
    if x % CHUNK_SIZE == CHUNK_SIZE - 1: targets.add((cx + 1, cz))
    if z % CHUNK_SIZE == 0: targets.add((cx, cz - 1))
    if z % CHUNK_SIZE == CHUNK_SIZE - 1: targets.add((cx, cz + 1))
    
    for c_coord in targets:
        if c_coord in chunks:
            chunks[c_coord].build_mesh()
    _last_cull_state = None

player_chunk = (0, 0)
_last_cull_state = None
_rendered_chunk_count = 0

def update_frustum_culling(force=True):
    """Camera View-Frustum Culling: disables rendering for chunks outside render distance or the player camera FOV."""
    global _last_cull_state, _rendered_chunk_count
    if player is None or not hasattr(camera, 'world_position'):
        return
        
    curr_cx, curr_cz = get_chunk_coord(player.x, player.z)
    cam_pos = camera.world_position
    cam_fwd = camera.forward
    
    fwd_len = math.sqrt(cam_fwd.x * cam_fwd.x + cam_fwd.z * cam_fwd.z)
    if fwd_len < 1e-4:
        fx, fz = 0.0, 1.0
    else:
        fx = cam_fwd.x / fwd_len
        fz = cam_fwd.z / fwd_len

    cull_state = (curr_cx, curr_cz, round(cam_pos.x, 1), round(cam_pos.z, 1), round(fx, 3), round(fz, 3), len(chunks))
    if not force and cull_state == _last_cull_state:
        return
    _last_cull_state = cull_state

    half_fov = (getattr(camera, 'fov', 85.0) or 85.0) * 0.5
    prox_sq = (CHUNK_SIZE * 1.5) ** 2
    rendered = 0
    
    for coord, c in chunks.items():
        cx, cz = coord
        if not c.has_mesh or max(abs(cx - curr_cx), abs(cz - curr_cz)) > RENDER_DISTANCE:
            should_enable = False
        else:
            dx = (cx + 0.5) * CHUNK_SIZE - cam_pos.x
            dz = (cz + 0.5) * CHUNK_SIZE - cam_pos.z
            dist_sq = dx * dx + dz * dz

            # Immediate proximity (player's chunk and 1-chunk ring around it): ALWAYS render to prevent popping under feet
            if dist_sq <= prox_sq:
                should_enable = True
            else:
                dist = math.sqrt(dist_sq)
                dot = fx * (dx / dist) + fz * (dz / dist)
                sin_r = min(1.0, 11.5 / dist)
                r_deg = math.degrees(math.asin(sin_r))
                max_deg = min(89.0, half_fov + r_deg + 15.0)
                should_enable = (dot >= math.cos(math.radians(max_deg)))

        if force or c.entity.enabled != should_enable:
            c.entity.enabled = should_enable
        if should_enable:
            rendered += 1

    _rendered_chunk_count = rendered

def _mesh_chunk_cb(cx, cz):
    coord = (cx, cz)
    if coord not in chunks:
        chunks[coord] = Chunk(cx, cz)
    chunks[coord].build_mesh()

def _unload_chunk_cb(cx, cz):
    coord = (cx, cz)
    c = chunks.pop(coord, None)
    if c is not None:
        destroy(c.entity)
    fc = fluid_chunks.pop(coord, None)
    if fc is not None:
        destroy(fc)
    if hasattr(chunk_store, 'pop_column'):
        chunk_store.pop_column(cx, cz)
    light_engine.pop_column(cx, cz)
    generated_chunks.discard(coord)

def update_active_chunks():
    """Update the active chunk window via ChunkMeshScheduler and refresh frustum culling."""
    global player_chunk
    curr_cx, curr_cz = get_chunk_coord(player.x, player.z) if player is not None else (0, 0)
    player_chunk = (curr_cx, curr_cz)
    mesh_scheduler.update_window(curr_cx, curr_cz)
    update_frustum_culling(force=True)

def process_chunk_queue(max_per_frame=2):
    """Time-sliced chunk builder via ChunkMeshScheduler (budgeted gen, mesh, and eviction)."""
    global _last_cull_state
    if player is None:
        return
    curr_cx, curr_cz = player_chunk
    stats = mesh_scheduler.step(
        curr_cx,
        curr_cz,
        generate_fn=lambda cx, cz: generate_chunk_data(cx, cz),
        mesh_fn=_mesh_chunk_cb,
        unload_fn=_unload_chunk_cb,
        budget_ms=max(game_config.mesh_budget_ms, 6.0),
        max_gen=max_per_frame,
        max_mesh=max(2, max_per_frame + 1),
        max_evict=4,
    )
    if stats.meshed > 0 or stats.evicted > 0:
        _last_cull_state = None

# ---------------------------------------------------------
# 3. Terraria Combat Feedback & Loot Drops
# ---------------------------------------------------------
class FloatingCombatText(Text):
    def __init__(self, text, position, text_color=rgb255(255, 140, 30), scale=1.5):
        super().__init__(
            text=str(text),
            position=position + Vec3(random.uniform(-0.15, 0.15), 0.5, random.uniform(-0.15, 0.15)),
            billboard=True,
            scale=scale,
            color=text_color,
            origin=(0, 0)
        )
        self.animate_position(self.position + Vec3(0, 1.3, 0), duration=0.6, curve=curve.out_quad)
        self.animate_color(color.clear, duration=0.5, delay=0.15)
        destroy(self, delay=0.65)

class TerrariaDrop(Entity):
    def __init__(self, item_name, position, count=1):
        self.item_name = item_name
        self.count = max(1, int(count))
        drop_color = color.cyan
        item_scale = 0.35
        
        if item_name == 'Gel':
            drop_color = rgb255(0, 200, 255, 220)
            item_scale = 0.3
        elif item_name == 'Lens':
            drop_color = color.white
            item_scale = 0.32
        elif item_name == 'Copper Coin':
            drop_color = color.gold
            item_scale = 0.28
            
        super().__init__(
            model='cube',
            color=drop_color,
            scale=item_scale,
            position=position + Vec3(0, 0.3, 0)
        )
        self.base_y = self.y
        self.age = 0.0
        self.max_lifetime = 60.0
        active_drops.append(self)

    def _despawn(self):
        if self in active_drops:
            active_drops.remove(self)
        destroy(self)

    def update(self):
        if menu_controller.simulation_paused:
            return
        dt = min(time.dt, 0.05)
        self.age += dt
        if self.age >= self.max_lifetime:
            self._despawn()
            return

        if player is not None and distance(self.position, player.position) > 42.0:
            self._despawn()
            return

        self.rotation_y += 120 * dt
        self.y = self.base_y + math.sin(self.age * 4.0) * 0.1

        if player is not None and distance(self.position, player.position) < 1.6:
            overflow = player_inventory.add_item(self.item_name, self.count)
            picked = self.count - overflow
            if picked > 0:
                FloatingCombatText(f"+{picked} {self.item_name}", player.position + Vec3(0, 1.8, 0), color.lime, scale=1.3)
                update_held_item()
            if overflow == 0:
                self._despawn()
            else:
                self.count = overflow

active_drops = []

# ---------------------------------------------------------
# 4. Terraria Entity Architecture (Mobs & AI)
# ---------------------------------------------------------
active_mobs = []

@dataclass(frozen=True)
class MobSpec:
    """Immutable enemy archetype configuration passed to TerrariaMob."""
    net_id: int
    name: str
    max_hp: int
    damage: int
    defense: int
    kb_resist: float
    drop_item: str
    foot_offset: float = 0.5
    mob_radius: float = 0.35


class TerrariaMob(Entity):
    def __init__(self, spec: MobSpec, **kwargs):
        super().__init__(**kwargs)
        self.net_id = spec.net_id
        self.mob_name = spec.name
        self.max_hp = spec.max_hp
        self.hp = spec.max_hp
        self.damage = spec.damage
        self.defense = spec.defense
        self.knockback_resist = spec.kb_resist
        self.drop_item = spec.drop_item
        self.foot_offset = spec.foot_offset
        self.mob_radius = spec.mob_radius
        self.is_mob = True
        
        self.velocity = Vec3(0, 0, 0)
        self.base_color = self.color
        self.hurt_timer = 0.0
        self.is_dead = False
        
        self.hp_bar_bg = Entity(parent=self, model='quad', color=color.black66, scale=(0.9, 0.1), y=1.2, billboard=True)
        self.hp_bar_fg = Entity(parent=self.hp_bar_bg, model='quad', color=color.green, scale=(0.95, 0.8), z=-0.01)
        self.hp_bar_bg.enabled = False
        
        active_mobs.append(self)
        
    def take_damage(self, amount, kb_direction):
        if self.is_dead:
            return
            
        mitigated = calculate_damage_mitigation(amount, self.defense)
        is_crit = random.random() < 0.15
        if is_crit:
            mitigated = int(mitigated * 1.5)
            
        self.hp -= mitigated
        
        text_col = color.gold if is_crit else rgb255(255, 140, 30)
        prefix = "CRIT! " if is_crit else ""
        FloatingCombatText(f"{prefix}{mitigated}", self.world_position + Vec3(0, 0.8, 0), text_col)
        
        kb_vec = (kb_direction.x, kb_direction.y, kb_direction.z) if hasattr(kb_direction, 'x') else tuple(kb_direction)
        kb_x, kb_y, kb_z = calculate_knockback(kb_vec, force=6.0, knockback_resist=self.knockback_resist)
        up_kb = 3.2 * max(0.0, 1.0 - self.knockback_resist)
        self.velocity += Vec3(kb_x, kb_y + up_kb, kb_z)
        
        self.color = color.red
        self.hurt_timer = 0.14
        
        self.hp_bar_bg.enabled = True
        ratio = max(0.0, self.hp / self.max_hp)
        self.hp_bar_fg.scale_x = max(0.01, 0.95 * ratio)
        self.hp_bar_fg.x = -0.475 + (0.475 * ratio)
        if ratio < 0.35:
            self.hp_bar_fg.color = color.red
        elif ratio < 0.65:
            self.hp_bar_fg.color = color.yellow
        else:
            self.hp_bar_fg.color = color.green
            
        if self.hp <= 0:
            self.die()
            
    def die(self):
        if self.is_dead:
            return
        self.is_dead = True
        
        for _ in range(6):
            p = Entity(
                model='cube',
                color=self.base_color,
                scale=random.uniform(0.1, 0.2),
                position=self.world_position + Vec3(random.uniform(-0.2, 0.2), 0.3, random.uniform(-0.2, 0.2))
            )
            p_dir = Vec3(random.uniform(-1, 1), random.uniform(0.5, 1.8), random.uniform(-1, 1)).normalized()
            p.animate_position(p.position + p_dir * random.uniform(1.0, 2.0), duration=0.35)
            p.animate_scale(0, duration=0.35)
            destroy(p, delay=0.4)
            
        table_id = mob_loot_table_id(self.net_id)
        if table_id is not None:
            is_night = time_of_day < 0.22 or time_of_day > 0.78
            ctx = LootContext(is_night=is_night, y_level=int(math.floor(self.y)))
            for idx, drop in enumerate(roll_loot_table(table_id, context=ctx)):
                offset = Vec3((idx - 0.5) * 0.35, 0.0, 0.0) if idx > 0 else Vec3.zero
                TerrariaDrop(drop.item_id, self.world_position + offset, count=drop.count)
        else:
            TerrariaDrop(self.drop_item, self.world_position)
        
        if self in active_mobs:
            active_mobs.remove(self)
        destroy(self)
        
    def check_ground_collision(self):
        curr_x = int(round(self.x))
        curr_z = int(round(self.z))
        foot_y = self.y - self.foot_offset
        curr_y = int(math.floor(foot_y + 0.5))
        
        if chunk_store.get_block_id(curr_x, curr_y, curr_z) != 0:
            self.y = curr_y + 0.5 + self.foot_offset
            self.velocity.y = max(0.0, self.velocity.y)
            return True
        return False

    def _hits_solid(self, tx, tz):
        min_bx = int(math.floor(tx - self.mob_radius + 0.5))
        max_bx = int(math.floor(tx + self.mob_radius + 0.5))
        min_bz = int(math.floor(tz - self.mob_radius + 0.5))
        max_bz = int(math.floor(tz + self.mob_radius + 0.5))
        body_y = int(math.floor(self.y - self.foot_offset + 0.3 + 0.5))
        head_y = int(math.floor(self.y + 0.25 + 0.5))
        check_ys = (body_y,) if body_y == head_y else (body_y, head_y)
        get_bid = chunk_store.get_block_id
        for bx in range(min_bx, max_bx + 1):
            for bz in range(min_bz, max_bz + 1):
                for by in check_ys:
                    if get_bid(bx, by, bz) != 0:
                        return True
        return False

    def move_horizontal_with_collision(self, dt):
        dt = min(dt, 0.05)
        dx = self.velocity.x * dt
        dz = self.velocity.z * dt
        if abs(dx) > 1e-6:
            if not self._hits_solid(self.x + dx, self.z):
                self.x += dx
            else:
                self.velocity.x = 0.0
        if abs(dz) > 1e-6:
            if not self._hits_solid(self.x, self.z + dz):
                self.z += dz
            else:
                self.velocity.z = 0.0


class Slime(TerrariaMob):
    """Blue & Green Slimes following Terraria AI_001_Slimes."""
    def __init__(self, is_green=False, **kwargs):
        if is_green:
            name = "Green Slime"
            col = rgb255(20, 220, 45, 230)
            m_scale = Vec3(0.85, 0.7, 0.85)
            spec = MobSpec(-3, name, 14, 6, 0, 0.0, "Gel", foot_offset=m_scale.y * 0.5)
        else:
            name = "Blue Slime"
            col = rgb255(0, 110, 255, 230)
            m_scale = Vec3(1.0, 0.8, 1.0)
            spec = MobSpec(1, name, 25, 7, 2, 0.2, "Gel", foot_offset=m_scale.y * 0.5)

        super().__init__(spec, model='cube', color=col, scale=m_scale, **kwargs)
        self.default_scale = Vec3(m_scale)
        self.is_green = is_green
        
        # Expressive Terraria Slime Face (White Sclera, Dark Pupils, Specular Highlights & Smile)
        eye_w, eye_h = 0.18, 0.22
        # Left eye
        self.eye_l = Entity(parent=self, model='cube', color=color.white, scale=(eye_w, eye_h, 0.06), position=(-0.22, 0.12, 0.50))
        self.pupil_l = Entity(parent=self.eye_l, model='cube', color=color.black, scale=(0.55, 0.55, 1.1), position=(0.0, -0.08, 0.05))
        self.glint_l = Entity(parent=self.eye_l, model='cube', color=color.white, scale=(0.25, 0.25, 1.2), position=(0.12, 0.12, 0.10))
        # Right eye
        self.eye_r = Entity(parent=self, model='cube', color=color.white, scale=(eye_w, eye_h, 0.06), position=(0.22, 0.12, 0.50))
        self.pupil_r = Entity(parent=self.eye_r, model='cube', color=color.black, scale=(0.55, 0.55, 1.1), position=(0.0, -0.08, 0.05))
        self.glint_r = Entity(parent=self.eye_r, model='cube', color=color.white, scale=(0.25, 0.25, 1.2), position=(0.12, 0.12, 0.10))
        # Cute gel mouth
        mouth_col = rgb255(10, 80, 20) if is_green else rgb255(0, 40, 100)
        self.mouth = Entity(parent=self, model='cube', color=mouth_col, scale=(0.24, 0.04, 0.06), position=(0.0, -0.14, 0.50))
        
        # Floating inner nucleus core
        core_col = rgb255(180, 255, 180, 240) if is_green else rgb255(180, 220, 255, 240)
        self.core = Entity(parent=self, model='cube', color=core_col, scale=(0.35, 0.35, 0.35), y=0.1)
        
        # In-world Terraria nametag
        self.nametag = Text(
            text=name,
            parent=self,
            y=0.9,
            scale=8,
            origin=(0, 0),
            color=color.lime if is_green else color.azure,
            billboard=True
        )
        self.jump_timer = random.uniform(1.2, 2.5)
        self.is_jumping = False
        
    def update(self):
        if self.is_dead or player is None or menu_controller.simulation_paused:
            return
            
        dt = min(time.dt, 0.05)
        # Orient horizontally toward the player so its face is clearly looking at the player
        self.look_at_2d(player.position, 'y')
            
        if self.hurt_timer > 0:
            self.hurt_timer -= dt
            if self.hurt_timer <= 0:
                self.color = self.base_color
                
        drag = max(0.0, 1.0 - 2.5 * dt)
        self.velocity.x *= drag
        self.velocity.z *= drag

        res = step_voxel_body(
            chunk_store,
            x=self.x, foot_y=self.y - self.foot_offset, z=self.z,
            vx=self.velocity.x, vy=self.velocity.y, vz=self.velocity.z,
            dt=dt, radius=self.mob_radius, height=self.foot_offset * 1.9,
            grounded=getattr(self, "on_ground", False), gravity=18.0,
        )
        self.x, self.y, self.z = res.x, res.foot_y + self.foot_offset, res.z
        self.velocity.x, self.velocity.y, self.velocity.z = res.vx, res.vy, res.vz
        self.on_ground = res.grounded
        on_ground = res.grounded
        if on_ground:
            if self.is_jumping:
                self.is_jumping = False
                self.scale = Vec3(self.default_scale.x * 1.2, self.default_scale.y * 0.75, self.default_scale.z * 1.2)
                self.animate_scale(self.default_scale, duration=0.2)
                
            self.jump_timer -= dt
            if 0 < self.jump_timer < 0.25:
                self.scale = Vec3(self.default_scale.x * 1.25, self.default_scale.y * 0.6, self.default_scale.z * 1.25)
                
            if self.jump_timer <= 0:
                self.is_jumping = True
                dist_to_p = distance_2d(self.position, player.position)
                
                if dist_to_p < 22.0:
                    dir_to_p = (Vec3(player.x - self.x, 0, player.z - self.z)).normalized()
                    self.velocity.x = dir_to_p.x * random.uniform(3.5, 5.0)
                    self.velocity.z = dir_to_p.z * random.uniform(3.5, 5.0)
                    self.velocity.y = random.uniform(7.0, 9.0)
                    self.jump_timer = random.uniform(1.3, 2.2)
                else:
                    angle = random.uniform(0, math.pi * 2)
                    self.velocity.x = math.cos(angle) * 2.0
                    self.velocity.z = math.sin(angle) * 2.0
                    self.velocity.y = 5.5
                    self.jump_timer = random.uniform(2.5, 4.0)
                    
                self.scale = Vec3(self.default_scale.x * 0.8, self.default_scale.y * 1.25, self.default_scale.z * 0.8)

        self.move_horizontal_with_collision(dt)
                
        if distance(self.position, player.position) < 1.4:
            damage_player(self.damage, (player.position - self.position).normalized())


class DemonEye(TerrariaMob):
    """Flying swooper following Terraria AI_002_FloatingEye."""
    _SPEC = MobSpec(2, "Demon Eye", 60, 18, 2, 0.2, "Lens")

    def __init__(self, **kwargs):
        super().__init__(
            self._SPEC,
            model='cube',
            color=color.white,
            scale=(0.8, 0.8, 0.9),
            **kwargs
        )
        self.iris = Entity(parent=self, model='cube', color=rgb255(180, 20, 20), scale=(0.5, 0.5, 0.1), z=0.46)
        self.pupil = Entity(parent=self.iris, model='cube', color=color.black, scale=(0.5, 0.5, 0.2), z=0.05)
        self.veins = Entity(parent=self, model='cube', color=rgb255(190, 30, 30), scale=(0.4, 0.4, 0.3), z=-0.5)
        self.swoop_timer = 0.0
        self.hover_angle = random.uniform(0, math.pi * 2)
        
    def update(self):
        if self.is_dead or player is None or menu_controller.simulation_paused:
            return
            
        dt = min(time.dt, 0.05)
        if self.hurt_timer > 0:
            self.hurt_timer -= dt
            if self.hurt_timer <= 0:
                self.color = self.base_color
                
        self.swoop_timer += dt
        dist = distance(self.position, player.position)
        self.look_at(player.position)
        
        if dist > 26.0:
            dir_vec = (player.position - self.position).normalized()
            self.velocity = dir_vec * 6.0
        elif dist < 3.5:
            dir_vec = (self.position - player.position).normalized()
            self.velocity = dir_vec * 5.0 + Vec3(0, 3.0, 0)
        else:
            self.hover_angle += 1.5 * dt
            target_pos = player.position + Vec3(
                math.cos(self.hover_angle) * 7.0,
                3.5 + math.sin(self.swoop_timer * 2.5) * 2.0,
                math.sin(self.hover_angle) * 7.0
            )
            dir_vec = (target_pos - self.position).normalized()
            self.velocity = dir_vec * 5.5
            
        self.position += self.velocity * dt
        
        if distance(self.position, player.position) < 1.3:
            recoil_dir = (self.position - player.position).normalized()
            damage_player(self.damage, -recoil_dir)
            self.velocity = recoil_dir * 7.0 + Vec3(0, 3.5, 0)
            self.position += self.velocity * dt


class Zombie(TerrariaMob):
    """Ground walker following Terraria AI_003_Fighter."""
    _SPEC = MobSpec(3, "Zombie", 45, 14, 6, 0.5, "Copper Coin", foot_offset=0.85)

    def __init__(self, **kwargs):
        super().__init__(
            self._SPEC,
            model='cube',
            color=rgb255(35, 75, 140),
            scale=(0.55, 0.7, 0.35),
            **kwargs
        )
        self.head = Entity(parent=self, model='cube', color=rgb255(65, 130, 60), scale=(0.8, 0.7, 0.8), y=0.85)
        self.left_arm = Entity(parent=self, model='cube', color=rgb255(65, 130, 60), scale=(0.3, 0.3, 1.2), position=(-0.55, 0.15, 0.5))
        self.right_arm = Entity(parent=self, model='cube', color=rgb255(65, 130, 60), scale=(0.3, 0.3, 1.2), position=(0.55, 0.15, 0.5))
        self.legs = Entity(parent=self, model='cube', color=rgb255(45, 50, 80), scale=(0.85, 0.8, 0.85), y=-0.8)
        self.step_timer = 0.0
        
    def update(self):
        if self.is_dead or player is None or menu_controller.simulation_paused:
            return
            
        dt = min(time.dt, 0.05)
        if self.hurt_timer > 0:
            self.hurt_timer -= dt
            if self.hurt_timer <= 0:
                self.color = self.base_color
                
        dist = distance_2d(self.position, player.position)
        dir_to_p = Vec3(0, 0, 0)
        if dist < 24.0:
            dir_to_p = (Vec3(player.x - self.x, 0, player.z - self.z)).normalized()
            self.velocity.x = dir_to_p.x * 2.3
            self.velocity.z = dir_to_p.z * 2.3
            self.look_at_2d(player.position, 'y')
            self.rotation_y += 180
            
            self.step_timer += dt * 6
            self.legs.rotation_x = math.sin(self.step_timer) * 22
        else:
            drag = max(0.0, 1.0 - 2.0 * dt)
            self.velocity.x *= drag
            self.velocity.z *= drag
            
        res = step_voxel_body(
            chunk_store,
            x=self.x, foot_y=self.y - self.foot_offset, z=self.z,
            vx=self.velocity.x, vy=self.velocity.y, vz=self.velocity.z,
            dt=dt, radius=self.mob_radius, height=self.foot_offset * 1.9,
            grounded=getattr(self, "on_ground", False), gravity=18.0,
        )
        self.x, self.y, self.z = res.x, res.foot_y + self.foot_offset, res.z
        self.velocity.x, self.velocity.y, self.velocity.z = res.vx, res.vy, res.vz
        self.on_ground = res.grounded
        if dist < 24.0 and should_mob_jump_obstacle(
            chunk_store, self.x, res.foot_y, self.z,
            dir_to_p.x, dir_to_p.z, self.mob_radius, self.foot_offset * 1.9,
            grounded=res.grounded, hit_horizontal=(res.hit_x or res.hit_z),
        ):
            self.velocity.y = 5.8
                
        if distance(self.position, player.position) < 1.4:
            damage_player(self.damage, (player.position - self.position).normalized())


# ---------------------------------------------------------
# 5. Player Health, Combat & Terraria HUD
# ---------------------------------------------------------
player_max_hp = 100
player_hp = 100
player_defense = 4
player_iframe_timer = 0.0
player_equipment = game_session.equipment
player_attack_cooldown = game_session.attack_cooldown
player_iframes = InvulnerabilityTracker(default_duration=0.65)
hud_vm = game_session.hud

hurt_vignette = None
hearts_fg = []

def update_hearts_hud():
    for i, fg in enumerate(hearts_fg):
        hp_threshold = (i + 1) * 20
        if player_hp >= hp_threshold:
            fg.color = color.red
        elif player_hp > (i * 20):
            fg.color = color.orange
        else:
            fg.color = color.dark_gray

def damage_player(raw_damage, kb_direction):
    global player_hp, player_iframe_timer
    if player_iframe_timer <= 0.0 and player_iframes.remaining > 0.0:
        player_iframes.reset()
    kb_tuple = (kb_direction.x, 0.0, kb_direction.z) if hasattr(kb_direction, 'x') else (kb_direction[0], 0.0, kb_direction[2])
    hit = resolve_attack(
        raw_damage=raw_damage,
        target_defense=player_equipment.total_defense(player_defense),
        kb_direction=kb_tuple,
        kb_force=5.5,
        target_kb_resist=player_equipment.total_knockback_resist(0.1),
        damage_type=DamageType.CONTACT,
        iframes=player_iframes,
    )
    if not hit.applied:
        return

    player_hp -= hit.damage
    player_iframe_timer = player_iframes.remaining
    hurt_vignette.enabled = True
    hurt_vignette.color = color.rgba(1, 0, 0, 0.35)
    hurt_vignette.animate_color(color.clear, duration=0.25)
    invoke(setattr, hurt_vignette, 'enabled', False, delay=0.28)

    player.kb_vx, _, player.kb_vz = hit.knockback
    player.vy = 4.0
    audio_bus.emit("player.hurt", position=(player.x, player.y, player.z))
    FloatingCombatText(f"-{hit.damage}", player.position + Vec3(0, 1.6, 0), color.red, scale=1.8)
    update_hearts_hud()

    if player_hp <= 0:
        respawn_player()

def respawn_player():
    global player_hp
    player_hp = player_max_hp
    update_hearts_hud()
    surface_y = get_terrain_height(0, 0)
    player.position = Vec3(0, surface_y + 0.5, 0)
    player.y = surface_y + 0.5
    player.vy = 0.0
    player.kb_vx = 0.0
    player.kb_vz = 0.0
    player.grounded = True
    FloatingCombatText("RESPAWNED!", player.position + Vec3(0, 1.8, 0), color.cyan, scale=2.0)

# ---------------------------------------------------------
# 6. Atmospheric Day / Night Cycle & Mob Spawner
# ---------------------------------------------------------
time_of_day = 0.25
day_cycle_speed = 0.005

sky_color_day = rgb255(135, 206, 235)
sky_box = None
_last_sky_rgb = None
_last_time_hud_text = ""
_last_shader_ambient = None

day_cycle = game_session.day_cycle
spawn_director = game_session.spawn_director
boss_manager = game_session.boss_manager

def update_day_night():
    global time_of_day, _last_sky_rgb, _last_time_hud_text, _last_shader_ambient
    dt = min(time.dt, 0.05)
    if abs(day_cycle.time_of_day - time_of_day) > 1e-4:
        day_cycle.time_of_day = time_of_day
    snap = day_cycle.advance(dt)
    time_of_day = snap.time_of_day

    weather_snap = weather_system.snapshot() if hasattr(weather_system, "snapshot") else None
    tint = compute_atmosphere_tint(snap.sky_rgb, weather_snap, game_session.effective_sky_ambient())

    if tint.sky_rgb != _last_sky_rgb:
        _last_sky_rgb = tint.sky_rgb
        current_sky = rgb255(*tint.sky_rgb)
        sky_box.color = current_sky
        scene.fog_color = current_sky
        scene.fog_density = tint.fog_density
        window.color = current_sky

    if _last_shader_ambient is None or abs(tint.shader_ambient - _last_shader_ambient) > 0.01:
        _last_shader_ambient = tint.shader_ambient
        for c in chunks.values():
            if c.has_mesh and c.entity is not None:
                c.entity.set_shader_input("u_sky_ambient", tint.shader_ambient)

    hud_vm.update_time_label(snap.hud_label)
    if snap.hud_label != _last_time_hud_text:
        _last_time_hud_text = snap.hud_label
        time_hud.text = snap.hud_label

spawn_cooldown = 2.0

def update_mob_spawner():
    global spawn_cooldown
    if game_config.difficulty == "peaceful":
        for mob in list(active_mobs):
            active_mobs.remove(mob)
            destroy(mob)
        return
    dt = min(time.dt, 0.05)
    spawn_cooldown -= dt
    if spawn_cooldown > 0 or player is None:
        return
    spawn_cooldown = 4.0
    
    for mob in list(active_mobs):
        if distance(mob.position, player.position) > 42.0:
            active_mobs.remove(mob)
            destroy(mob)
            
    if len(active_mobs) >= 4:
        return
        
    angle = random.uniform(0, math.pi * 2)
    dist = random.uniform(16.0, 24.0)
    sx = int(round(player.x + math.cos(angle) * dist))
    sz = int(round(player.z + math.sin(angle) * dist))
    
    sy = -999
    get_bid = chunk_store.get_block_id
    for y in range(25, -9, -1):
        if get_bid(sx, y, sz) != 0:
            sy = y
            break
            
    if sy == -999:
        return
        
    is_night = (0.50 <= time_of_day <= 0.88)
    
    if is_night:
        if random.random() < 0.5:
            DemonEye(position=Vec3(sx, sy + random.uniform(4.0, 6.0), sz))
        else:
            Zombie(position=Vec3(sx, sy + 1.4, sz))
    else:
        is_green = (random.random() < 0.4)
        Slime(is_green=is_green, position=Vec3(sx, sy + 1.0, sz))

# ---------------------------------------------------------
# 7. Voxel Player Controller & Safe Surface Spawn
# ---------------------------------------------------------
class VoxelPlayerController(Entity):
    def __init__(self, position=Vec3(0, 0, 0), **kwargs):
        super().__init__()
        self.position = position
        self.speed = 5.2
        self.radius = 0.28
        self.height = 1.75
        self.eye_height = 1.55
        self.air_time = 0.0
        
        self.camera_pivot = Entity(parent=self, y=self.eye_height)
        camera.parent = self.camera_pivot
        camera.position = Vec3.zero
        camera.rotation = Vec3.zero
        camera.fov = 85
        camera.clip_plane_near = 0.05
        camera.clip_plane_far = 160
        
        mouse.locked = True
        self._mouse_skip_frames = 3
        self.mouse_sensitivity = Vec2(40, 40)
        
        self.vy = 0.0
        self.kb_vx = 0.0
        self.kb_vz = 0.0
        self.grounded = True
        self.jump_impulse = 8.2
        self.fall_start_y = None
        
        self.cursor = Entity(parent=camera.ui, model='quad', color=color.white, scale=0.012)
        
        for key, value in kwargs.items():
            setattr(self, key, value)

    def is_colliding(self, px, py, pz):
        return is_aabb_colliding(chunk_store, px, py, pz, self.radius, self.height)

    def _update_mouse_look(self):
        if not mouse.locked:
            return
        if self._mouse_skip_frames > 0:
            self._mouse_skip_frames -= 1
            return
        vx = clamp(mouse.velocity[0], -0.20, 0.20)
        vy = clamp(mouse.velocity[1], -0.20, 0.20)
        self.rotation_y += vx * self.mouse_sensitivity[1]
        self.camera_pivot.rotation_x = clamp(
            self.camera_pivot.rotation_x - vy * self.mouse_sensitivity[0],
            -89, 89
        )

    def update(self):
        if menu_controller.simulation_paused:
            return
        dt = min(time.dt, 0.05)
        self._update_mouse_look()

        rot_rad = math.radians(self.rotation_y)
        sin_r, cos_r = math.sin(rot_rad), math.cos(rot_rad)
        fwd = Vec3(sin_r, 0, cos_r)
        rgt = Vec3(cos_r, 0, -sin_r)

        move_dir = Vec3(0, 0, 0)
        if held_keys['w']: move_dir += fwd
        if held_keys['s']: move_dir -= fwd
        if held_keys['d']: move_dir += rgt
        if held_keys['a']: move_dir -= rgt

        fp = fluid_engine.sample_physics(self.x, self.y + 0.5, self.z)
        sneaking = bool(held_keys['left control'])
        speed_mult = 0.45 if sneaking else (1.45 if held_keys['left shift'] else 1.0)

        move_vx = 0.0
        move_vz = 0.0
        if move_dir.length_squared() > 0:
            move_dir = move_dir.normalized()
            move_vx = move_dir.x * self.speed * speed_mult
            move_vz = move_dir.z * self.speed * speed_mult

        if not self.grounded and self.fall_start_y is None:
            self.fall_start_y = self.y
        elif not self.grounded and self.vy > 0:
            self.fall_start_y = max(self.fall_start_y or self.y, self.y)

        res = step_voxel_body(
            chunk_store,
            x=self.x, foot_y=self.y, z=self.z,
            vx=move_vx + self.kb_vx, vy=self.vy, vz=move_vz + self.kb_vz,
            dt=dt, radius=self.radius, height=self.height,
            grounded=self.grounded,
            prevent_ledge_fall=sneaking,
            in_fluid=fp.in_fluid,
            fluid_drag=fp.drag,
            swim_up=bool(held_keys['space']),
            fall_start_y=self.fall_start_y,
        )
        self.x, self.y, self.z = res.x, res.foot_y, res.z
        self.vy, self.grounded = res.vy, res.grounded
        if res.hit_x:
            self.kb_vx = 0.0
        if res.hit_z:
            self.kb_vz = 0.0
        if res.grounded:
            self.air_time = 0.0
            self.fall_start_y = None
            if res.fall_damage > 0:
                damage_player(res.fall_damage * 5, Vec3(0, 0, 0))
        else:
            self.air_time += dt

        decay = max(0.0, 1.0 - 8.0 * dt)
        self.kb_vx *= decay
        self.kb_vz *= decay

    def input(self, key):
        if menu_controller.simulation_paused:
            return
        if key == 'space' and self.grounded:
            self.vy = self.jump_impulse
            self.grounded = False


def can_place_block_at(place_pos, player_controller=None):
    """Return True if place_pos is unoccupied and does not overlap the player's AABB."""
    if chunk_store.get_block_id(*place_pos) != 0:
        return False
    p = player_controller if player_controller is not None else player
    if p is None:
        return True
    bx, by, bz = place_pos
    px, py, pz = p.x, p.y, p.z
    overlap_x = (px + p.radius) > (bx - 0.5) and (px - p.radius) < (bx + 0.5)
    overlap_z = (pz + p.radius) > (bz - 0.5) and (pz - p.radius) < (bz + 0.5)
    overlap_y = (py + p.height - 0.02) > (by - 0.5) and (py + 0.02) < (by + 0.5)
    return not (overlap_x and overlap_y and overlap_z)


def find_safe_spawn(start_x=0, start_z=0, max_attempts=64):
    """Return (sx, surface_y, sz) with at least 2 blocks of vertical headroom above surface_y."""
    sx = int(round(start_x))
    sz = int(round(start_z))
    get_bid = chunk_store.get_block_id
    for _ in range(max_attempts):
        sy = get_terrain_height(sx, sz)
        if get_bid(sx, sy + 1, sz) == 0 and get_bid(sx, sy + 2, sz) == 0:
            return sx, sy, sz
        sx += 2
    sx = int(round(start_x))
    sy = get_terrain_height(sx, sz)
    for y in range(28, sy - 1, -1):
        if get_bid(sx, y, sz) != 0:
            return sx, y, sz
    return sx, sy, sz


player = None
last_cx = 0
last_cz = 0
held_item = None
hud_text = None
coord_text = None
time_hud = None
held_item_mesh_cache = {}

_CUBE_FACES = (
    ('top',    'top',    (Vec3(-0.5,  0.5, -0.5), Vec3( 0.5,  0.5, -0.5), Vec3( 0.5,  0.5,  0.5), Vec3(-0.5,  0.5,  0.5))),
    ('bottom', 'bottom', (Vec3(-0.5, -0.5,  0.5), Vec3( 0.5, -0.5,  0.5), Vec3( 0.5, -0.5, -0.5), Vec3(-0.5, -0.5, -0.5))),
    ('side',   'side_x', (Vec3(-0.5, -0.5,  0.5), Vec3(-0.5, -0.5, -0.5), Vec3(-0.5,  0.5, -0.5), Vec3(-0.5,  0.5,  0.5))),
    ('side',   'side_x', (Vec3( 0.5, -0.5, -0.5), Vec3( 0.5, -0.5,  0.5), Vec3( 0.5,  0.5,  0.5), Vec3( 0.5,  0.5, -0.5))),
    ('side',   'side_z', (Vec3( 0.5, -0.5,  0.5), Vec3(-0.5, -0.5,  0.5), Vec3(-0.5,  0.5,  0.5), Vec3( 0.5,  0.5,  0.5))),
    ('side',   'side_z', (Vec3(-0.5, -0.5, -0.5), Vec3( 0.5, -0.5, -0.5), Vec3( 0.5,  0.5, -0.5), Vec3(-0.5,  0.5, -0.5))),
)

def make_cube_mesh(tex_data):
    verts = []
    tris = []
    uvs = []
    colors = []
    idx = 0
    for tex_key, shade_key, corners in _CUBE_FACES:
        verts.extend(corners)
        tris.extend([(idx, idx + 1, idx + 2), (idx, idx + 2, idx + 3)])
        uvs.extend(get_face_uvs(*tex_data[tex_key]))
        colors.extend(FACE_COLORS[shade_key])
        idx += 4
    return Mesh(vertices=verts, triangles=tris, uvs=uvs, colors=colors, mode='triangle')

def update_held_item():
    stack = player_inventory.selected_stack
    slot_num = player_inventory.selected_slot + 1
    if stack is None:
        if hud_text is not None:
            hud_text.text = f"[{slot_num}] EMPTY"
        if held_item is not None:
            held_item.enabled = False
        return

    if hud_text is not None:
        hud_text.text = f"[{slot_num}] {stack.item_def.display_name.upper()} x{stack.count}"
    block_name = stack.item_def.placeable_block
    if held_item is not None:
        if block_name is None:
            held_item.enabled = False
        else:
            if block_name not in held_item_mesh_cache:
                tex_data = BLOCK_TEXTURES.get(block_name, BLOCK_TEXTURES['stone'])
                held_item_mesh_cache[block_name] = make_cube_mesh(tex_data)
            held_item.model = held_item_mesh_cache[block_name]
            held_item.texture = atlas
            held_item.enabled = True

def arm_swing():
    held_item.position = Vec2(0.55, -0.35)
    held_item.rotation = Vec3(25, -20, 20)
    invoke(setattr, held_item, 'position', Vec2(0.6, -0.4), delay=0.08)
    invoke(setattr, held_item, 'rotation', Vec3(15, -30, 10), delay=0.08)

# ---------------------------------------------------------
# 8. Main Loop Update & Input Handling
# ---------------------------------------------------------

def find_melee_target(origin, forward, max_dist, mobs):
    """Return closest living mob inside melee cone within max_dist (occluded by solid terrain)."""
    hit_mob = None
    min_mob_dist = max_dist
    for mob in mobs:
        if mob.is_dead:
            continue
        to_mob = mob.position + Vec3(0, mob.scale_y * 0.5, 0) - origin
        proj = to_mob.dot(forward)
        if 0 < proj < min_mob_dist:
            perp_dist = (to_mob - forward * proj).length()
            if perp_dist < max(mob.scale_x, mob.scale_y) * 0.75:
                hit_mob = mob
                min_mob_dist = proj
    return hit_mob


_last_coord_text = ""
perf_hud = None
pause_overlay = None
particle_entity = None
_menu_backdrop = None
_hud_root = None
_title_panel = None
_pause_panel = None
_settings_panel = None
_inventory_panel = None
_settings_buttons = {}
_inv_slot_buttons = []
_inv_craft_buttons = []
_inv_craft_recipe_ids = []

block_outline = None
block_crack = None
mine_bar_bg = None
mine_bar_fg = None
boss_entity = None
boss_bar_bg = None
boss_bar_fg = None
boss_bar_text = None

_DIFFICULTIES = ("peaceful", "normal", "hard")
_FOV_OPTIONS = (70.0, 80.0, 90.0, 100.0)
_VOL_OPTIONS = (0.0, 0.5, 0.8, 1.0)


def _refresh_settings_labels():
    draft = getattr(menu_controller, "_settings_draft", None) or {}
    diff = draft.get("difficulty", game_config.difficulty)
    dbg = draft.get("show_debug_hud", game_config.show_debug_hud)
    fov = float(draft.get("fov", game_config.fov))
    vol = float(draft.get("master_volume", game_config.master_volume))
    if "difficulty" in _settings_buttons:
        _settings_buttons["difficulty"].text = f"Difficulty: {str(diff).upper()}"
    if "debug_hud" in _settings_buttons:
        _settings_buttons["debug_hud"].text = f"Debug HUD (F3): {'ON' if dbg else 'OFF'}"
    if "fov" in _settings_buttons:
        _settings_buttons["fov"].text = f"FOV: {int(round(fov))}"
    if "master_volume" in _settings_buttons:
        _settings_buttons["master_volume"].text = f"Master Volume: {int(round(vol * 100))}%"


def _render_menu_overlay(menu_snap):
    """Sync Ursina menu panels and mouse lock from a MenuSnapshot."""
    was_locked = bool(mouse.locked)
    mouse.locked = menu_snap.mouse_locked
    mouse.visible = not menu_snap.mouse_locked
    if menu_snap.mouse_locked and not was_locked:
        mouse.position = Vec2(0, 0)
        if player is not None:
            player._mouse_skip_frames = 3
    screen = menu_snap.screen
    show_any = screen in (MenuScreen.TITLE, MenuScreen.PAUSE, MenuScreen.SETTINGS, MenuScreen.INVENTORY)
    if _menu_backdrop is not None:
        _menu_backdrop.enabled = show_any
    if _title_panel is not None:
        _title_panel.enabled = (screen == MenuScreen.TITLE)
    if _pause_panel is not None:
        _pause_panel.enabled = (screen == MenuScreen.PAUSE)
    if _settings_panel is not None:
        _settings_panel.enabled = (screen == MenuScreen.SETTINGS)
        if screen == MenuScreen.SETTINGS:
            _refresh_settings_labels()
    if _inventory_panel is not None:
        _inventory_panel.enabled = (screen == MenuScreen.INVENTORY)
        if screen == MenuScreen.INVENTORY:
            _refresh_inventory_panel(hud_vm.sync(force=True))
    if pause_overlay is not None:
        pause_overlay.enabled = False
    if _hud_root is not None:
        _hud_root.enabled = (screen in (MenuScreen.IN_GAME, MenuScreen.INVENTORY, MenuScreen.PAUSE))
    if held_item is not None:
        held_item.enabled = menu_snap.mouse_locked and player is not None
    if player is not None and getattr(player, "cursor", None) is not None:
        player.cursor.enabled = menu_snap.mouse_locked


def _process_menu_actions():
    """Execute declarative MenuAction commands emitted by MenuController."""
    global ACTIVE_WORLD_DIR, save_manager
    for action in menu_controller.drain_actions():
        if action.kind == "save_world":
            save_game()
            if player is not None:
                FloatingCombatText("SAVED!", player.position + Vec3(0, 1.8, 0), color.cyan, scale=1.5)
        elif action.kind in ("launch_world", "create_world"):
            ACTIVE_WORLD_DIR = Path(action.payload["world_dir"])
            save_manager = WorldSaveManager(ACTIVE_WORLD_DIR)
            unload_world()
            _init_initial_world(load_existing=(action.kind == "launch_world"))
        elif action.kind == "save_and_quit_to_title":
            if action.payload.get("save", False):
                save_game()
            unload_world()
        elif action.kind == "apply_config":
            cfg = config_manager.config
            camera.fov = cfg.fov
            frame_profiler.enabled = cfg.show_debug_hud
            if perf_hud is not None:
                perf_hud.enabled = cfg.show_debug_hud
        elif action.kind == "quit_app":
            if action.payload.get("save", False):
                save_game()
            application.quit()


def _init_menu_ui():
    """Create clickable Ursina Title, Pause, and Settings overlays driven by MenuController."""
    global _menu_backdrop, _title_panel, _pause_panel, _settings_panel
    _settings_buttons.clear()

    _menu_backdrop = Entity(
        parent=camera.ui,
        model='quad',
        color=color.rgba(0.05, 0.07, 0.12, 0.72),
        scale=(2, 2),
        z=-0.5,
        enabled=False,
    )

    # 1. Title Screen Panel
    _title_panel = Entity(parent=camera.ui, z=-1.0, enabled=False)
    Text(
        parent=_title_panel,
        text="MINERIA",
        origin=(0, 0),
        y=0.28,
        scale=3.5,
        color=color.white,
    )
    Text(
        parent=_title_panel,
        text="Minecraft World + Terraria Survival",
        origin=(0, 0),
        y=0.19,
        scale=1.2,
        color=color.azure,
    )

    Button(
        parent=_title_panel,
        text="Play",
        scale=(0.34, 0.075),
        y=0.05,
        color=rgb255(46, 139, 87),
        on_click=lambda: menu_controller.play_default_or_new(SAVES_ROOT, fallback_seed=seed_val),
    )
    Button(
        parent=_title_panel,
        text="Settings",
        scale=(0.34, 0.075),
        y=-0.05,
        color=rgb255(60, 75, 100),
        on_click=menu_controller.open_settings,
    )
    Button(
        parent=_title_panel,
        text="Quit",
        scale=(0.34, 0.075),
        y=-0.15,
        color=rgb255(140, 50, 50),
        on_click=menu_controller.quit_app,
    )

    # 2. Pause Screen Panel
    _pause_panel = Entity(parent=camera.ui, z=-1.0, enabled=False)
    Text(
        parent=_pause_panel,
        text="PAUSED",
        origin=(0, 0),
        y=0.26,
        scale=2.6,
        color=color.white,
    )
    Button(
        parent=_pause_panel,
        text="Resume",
        scale=(0.34, 0.07),
        y=0.12,
        color=rgb255(46, 139, 87),
        on_click=menu_controller.resume,
    )
    Button(
        parent=_pause_panel,
        text="Save World",
        scale=(0.34, 0.07),
        y=0.03,
        color=rgb255(55, 95, 135),
        on_click=menu_controller.quick_save,
    )
    Button(
        parent=_pause_panel,
        text="Settings",
        scale=(0.34, 0.07),
        y=-0.06,
        color=rgb255(60, 75, 100),
        on_click=menu_controller.open_settings,
    )
    Button(
        parent=_pause_panel,
        text="Main Menu",
        scale=(0.34, 0.07),
        y=-0.15,
        color=rgb255(120, 85, 45),
        on_click=menu_controller.save_and_quit_to_title,
    )
    Button(
        parent=_pause_panel,
        text="Quit Game",
        scale=(0.34, 0.07),
        y=-0.24,
        color=rgb255(140, 50, 50),
        on_click=menu_controller.quit_app,
    )

    # 3. Settings Screen Panel
    _settings_panel = Entity(parent=camera.ui, z=-1.0, enabled=False)
    Text(
        parent=_settings_panel,
        text="SETTINGS",
        origin=(0, 0),
        y=0.28,
        scale=2.4,
        color=color.white,
    )

    def _cycle_difficulty():
        draft = getattr(menu_controller, "_settings_draft", {})
        cur = draft.get("difficulty", game_config.difficulty)
        idx = (_DIFFICULTIES.index(cur) + 1) % len(_DIFFICULTIES) if cur in _DIFFICULTIES else 1
        menu_controller.set_setting("difficulty", _DIFFICULTIES[idx])
        _refresh_settings_labels()

    def _toggle_debug():
        draft = getattr(menu_controller, "_settings_draft", {})
        cur = bool(draft.get("show_debug_hud", game_config.show_debug_hud))
        menu_controller.set_setting("show_debug_hud", not cur)
        _refresh_settings_labels()

    def _cycle_fov():
        draft = getattr(menu_controller, "_settings_draft", {})
        cur = float(draft.get("fov", game_config.fov))
        nxt = next((v for v in _FOV_OPTIONS if v > cur + 0.5), _FOV_OPTIONS[0])
        menu_controller.set_setting("fov", nxt)
        _refresh_settings_labels()

    def _cycle_vol():
        draft = getattr(menu_controller, "_settings_draft", {})
        cur = float(draft.get("master_volume", game_config.master_volume))
        nxt = next((v for v in _VOL_OPTIONS if v > cur + 0.05), _VOL_OPTIONS[0])
        menu_controller.set_setting("master_volume", nxt)
        _refresh_settings_labels()

    _settings_buttons["difficulty"] = Button(
        parent=_settings_panel, text="", scale=(0.42, 0.068), y=0.14,
        color=rgb255(60, 75, 100), on_click=_cycle_difficulty,
    )
    _settings_buttons["debug_hud"] = Button(
        parent=_settings_panel, text="", scale=(0.42, 0.068), y=0.05,
        color=rgb255(60, 75, 100), on_click=_toggle_debug,
    )
    _settings_buttons["fov"] = Button(
        parent=_settings_panel, text="", scale=(0.42, 0.068), y=-0.04,
        color=rgb255(60, 75, 100), on_click=_cycle_fov,
    )
    _settings_buttons["master_volume"] = Button(
        parent=_settings_panel, text="", scale=(0.42, 0.068), y=-0.13,
        color=rgb255(60, 75, 100), on_click=_cycle_vol,
    )
    Button(
        parent=_settings_panel, text="Apply", scale=(0.19, 0.07), x=-0.11, y=-0.24,
        color=rgb255(46, 139, 87), on_click=menu_controller.apply_settings_and_back,
    )
    Button(
        parent=_settings_panel, text="Back", scale=(0.19, 0.07), x=0.11, y=-0.24,
        color=rgb255(110, 60, 60), on_click=menu_controller.go_back,
    )
    _refresh_settings_labels()

    # 4. Inventory & Crafting Panel (36 slots + 6 craftable buttons)
    global _inventory_panel
    _inv_slot_buttons.clear()
    _inv_craft_buttons.clear()
    _inv_craft_recipe_ids.clear()
    _inventory_panel = Entity(parent=camera.ui, z=-1.0, enabled=False)
    Text(
        parent=_inventory_panel,
        text="INVENTORY & CRAFTING (E / ESC to Close)",
        origin=(0, 0),
        y=0.36,
        scale=1.6,
        color=color.white,
    )

    def _on_inv_slot_click(slot_idx):
        hud_vm.click_slot(slot_idx)
        update_held_item()
        _refresh_inventory_panel(hud_vm.sync(force=True))

    for idx in range(36):
        row = idx // 9
        col = idx % 9
        bx = -0.36 + col * 0.09
        by = 0.22 - row * 0.095
        btn = Button(
            parent=_inventory_panel,
            text=" ",
            scale=(0.082, 0.082),
            x=bx,
            y=by,
            color=rgb255(52, 62, 80),
            on_click=lambda i=idx: _on_inv_slot_click(i),
        )
        if btn.text_entity is not None:
            btn.text_entity.scale *= 0.48
        _inv_slot_buttons.append(btn)

    def _on_craft_btn(c_idx):
        if c_idx < len(_inv_craft_recipe_ids) and _inv_craft_recipe_ids[c_idx]:
            craft_recipe(_inv_craft_recipe_ids[c_idx])
            _refresh_inventory_panel(hud_vm.sync(force=True))

    for c_idx in range(6):
        c_btn = Button(
            parent=_inventory_panel,
            text=" ",
            scale=(0.24, 0.055),
            x=-0.26 + (c_idx % 3) * 0.26,
            y=-0.20 - (c_idx // 3) * 0.07,
            color=rgb255(46, 110, 82),
            enabled=False,
            on_click=lambda ci=c_idx: _on_craft_btn(ci),
        )
        if c_btn.text_entity is not None:
            c_btn.text_entity.scale *= 0.65
        _inv_craft_buttons.append(c_btn)
        _inv_craft_recipe_ids.append(None)


def _refresh_inventory_panel(snap):
    if snap is None or not _inv_slot_buttons:
        return
    craftable = CraftingEngine.list_craftable(
        player_inventory, station=get_active_crafting_station()
    )
    slots, crafts = build_inventory_panel_rows(snap, craftable)
    for i, btn in enumerate(_inv_slot_buttons):
        if i < len(slots):
            s = slots[i]
            btn.text = s.label
            btn.color = rgb255(85, 115, 155) if s.is_selected else rgb255(52, 62, 80)
    for ci, btn in enumerate(_inv_craft_buttons):
        if ci < len(crafts):
            c = crafts[ci]
            _inv_craft_recipe_ids[ci] = c.recipe_id
            btn.text = c.label
            btn.enabled = True
        else:
            _inv_craft_recipe_ids[ci] = None
            btn.enabled = False

SOUND_ASSET_MAP = {}
_active_music_audio = None


def _play_ursina_audio(ev):
    """Ursina/Panda3D audio sink for SoundEventBus; safely no-ops if clip asset is absent."""
    global _active_music_audio
    clip_path = SOUND_ASSET_MAP.get(ev.sound_id)
    if not clip_path or not (PROJECT_DIR / clip_path).exists():
        return
    is_music = ev.category.value == "music"
    if is_music and _active_music_audio is not None:
        _active_music_audio.stop()
    snd = Audio(
        clip_path,
        volume=ev.gain,
        pitch=ev.pitch,
        loop=is_music,
        autoplay=True,
    )
    if hasattr(snd, "balance"):
        snd.balance = ev.pan
    if is_music:
        _active_music_audio = snd


def render_particles():
    """Upload active ParticlePool entries as a single batched camera-facing billboard mesh."""
    global particle_entity
    buf = particle_pool.pack_billboard_buffer()
    if not buf:
        if particle_entity is not None:
            particle_entity.enabled = False
        return

    count = len(buf) // 8
    right = camera.right if camera is not None else Vec3(1, 0, 0)
    up = camera.up if camera is not None else Vec3(0, 1, 0)
    rx, ry, rz = right.x, right.y, right.z
    ux, uy, uz = up.x, up.y, up.z

    verts = []
    cols = []
    tris = []
    for i in range(count):
        base = i * 8
        px, py, pz, size, r, g, b, a = (
            buf[base], buf[base + 1], buf[base + 2], buf[base + 3],
            buf[base + 4], buf[base + 5], buf[base + 6], buf[base + 7],
        )
        hs = size * 0.5
        hx, hy, hz = rx * hs, ry * hs, rz * hs
        vx, vy, vz = ux * hs, uy * hs, uz * hs
        v0 = (px - hx - vx, py - hy - vy, pz - hz - vz)
        v1 = (px + hx - vx, py + hy - vy, pz + hz - vz)
        v2 = (px + hx + vx, py + hy + vy, pz + hz + vz)
        v3 = (px - hx + vx, py - hy + vy, pz - hz + vz)
        vi = i * 4
        verts.extend((v0, v1, v2, v3))
        c = color.rgba(r, g, b, a)
        cols.extend((c, c, c, c))
        tris.extend((vi, vi + 1, vi + 2, vi, vi + 2, vi + 3))

    pmesh = Mesh(vertices=verts, triangles=tris, colors=cols, mode='triangle', static=False)
    if particle_entity is None:
        particle_entity = Entity(model=pmesh, double_sided=True)
        particle_entity.set_transparency(True)
        particle_entity.setBin("transparent", 1)
        particle_entity.setDepthWrite(False)
    else:
        particle_entity.model = pmesh
        particle_entity.enabled = True

def update():
    global last_cx, last_cz, player_iframe_timer, _last_coord_text

    with frame_profiler.frame():
        dt = min(time.dt, 0.05)

        # Menu / pause state machine & audio bus tick
        menu_snap = menu_controller.poll_snapshot()
        if menu_snap is not None:
            _render_menu_overlay(menu_snap)
        _process_menu_actions()

        audio_bus.advance_time(dt)
        if player is not None:
            fp = fluid_engine.sample_physics(player.x, player.y, player.z)
            audio_bus.set_listener(
                (camera.world_position.x, camera.world_position.y, camera.world_position.z),
                forward=(camera.forward.x, camera.forward.y, camera.forward.z),
                up=(camera.up.x, camera.up.y, camera.up.z),
                submerged=fp.in_fluid,
            )
            audio_bus.select_music_track(
                is_night=day_cycle.snapshot().is_night,
                boss_active=(boss_manager.active_boss is not None),
            )
        audio_bus.flush()

        if menu_controller.simulation_paused:
            return

        player_iframes.tick(dt)
        player_attack_cooldown.tick(dt)
        player_iframe_timer = player_iframes.remaining

        # Void fall protection: immediately restore player to surface if falling out of world
        if player.y < -12:
            rx, sy, rz = find_safe_spawn(player.x, player.z)
            player.position = Vec3(rx, sy + 0.5, rz)
            player.y = sy + 0.5
            player.vy = 0.0
            player.kb_vx = 0.0
            player.kb_vz = 0.0
            player.grounded = True

        with frame_profiler.stage("lighting"):
            if light_engine.pending_updates > 0:
                _, lit_chunks = light_engine.step(max_nodes=256)
                for coord in lit_chunks:
                    if coord in chunks and chunks[coord].has_mesh:
                        mesh_scheduler.enqueue_mesh(coord, priority=MeshPriority.STREAM)

        with frame_profiler.stage("chunks"):
            curr_cx, curr_cz = get_chunk_coord(player.x, player.z)
            if (curr_cx, curr_cz) != (last_cx, last_cz):
                last_cx, last_cz = curr_cx, curr_cz
                update_active_chunks()
            process_chunk_queue(max_per_frame=2)
            update_frustum_culling(force=False)

        with frame_profiler.stage("fluids"):
            _, fluid_dirty = fluid_engine.step(dt, max_updates=128)
            for fcx, fcz in fluid_dirty:
                upload_fluid_chunk(fcx, fcz)
            if player is not None:
                fp = fluid_engine.sample_physics(player.x, player.y, player.z)
                if fp.in_fluid and fp.contact_dps > 0.0:
                    damage_player(max(1, int(fp.contact_dps * dt)), Vec3(0, 0, 0))

        with frame_profiler.stage("weather_particles"):
            weather_snap = weather_system.step(dt)
            if player is not None:
                biome_id = world_generator.get_biome(int(player.x), int(player.z)).biome_id
                particle_pool.emit_weather_ambient(
                    (player.x, player.y, player.z),
                    weather_system,
                    biome_id=biome_id,
                    is_night=day_cycle.snapshot().is_night,
                    dt_s=dt,
                )
            particle_pool.step(dt, chunk_store=chunk_store)
            render_particles()

        with frame_profiler.stage("entities"):
            update_day_night()
            update_mob_spawner()
            if boss_manager.active_boss is not None and player is not None:
                boss_res = boss_manager.step(
                    (player.x, player.y, player.z),
                    dt,
                    is_night=day_cycle.snapshot().is_night,
                    solid_fn=lambda ix, iy, iz: chunk_store.get_block_id(ix, iy, iz) != 0,
                )
                if boss_res is not None:
                    if boss_res.banner_event:
                        FloatingCombatText(boss_res.banner_event, player.position + Vec3(0, 2.2, 0), color.gold, scale=1.8)
                    if boss_res.defeated:
                        for item_id, qty in boss_res.loot_drops:
                            TerrariaDrop(item_id, player.position + Vec3(0, 1.0, 0), count=qty)

        # Sync 3D boss entity & top-center Boss HP bar
        bs = build_boss_render_state(boss_manager)
        if boss_entity is not None:
            boss_entity.enabled = bs.active
            if bs.active:
                boss_entity.position = Vec3(*bs.position)
                boss_entity.scale = Vec3(*bs.scale)
                boss_entity.color = rgb255(*bs.color_rgb)
        if boss_bar_bg is not None and boss_bar_fg is not None and boss_bar_text is not None:
            boss_bar_bg.enabled = bs.active
            boss_bar_fg.enabled = bs.active
            boss_bar_text.enabled = bs.active
            if bs.active:
                boss_bar_fg.scale_x = max(0.001, 0.45 * bs.hp_ratio)
                boss_bar_text.text = f"{bs.display_name}  ({bs.hp}/{bs.max_hp})"

        # Block targeting, mining progress & crack overlay (skip mining when aiming at a mob)
        target_pos = None
        mine_progress = 0.0
        if player is not None:
            block_hit = voxel_raycast(camera.world_position, camera.forward, max_distance=6.0, world_dict=chunk_store)
            if block_hit:
                target_pos = block_hit['block']
                aiming_mob = find_melee_target(camera.world_position, camera.forward, min(4.2, block_hit['distance']), active_mobs)
                if held_keys['left mouse'] and aiming_mob is None:
                    block_name = chunk_store.get_block_name(*target_pos)
                    sel = player_inventory.selected_stack
                    tool_id = sel.item_id if sel is not None else None
                    if block_name is not None:
                        broken, mine_progress = mining_session.tick(dt, target_pos, block_name, tool_id)
                        if broken:
                            del_block(*target_pos)
                            audio_bus.emit(block_break_sound_id(block_name), position=target_pos)
                            particle_pool.emit_block_break(target_pos)
                            rebuild_chunks_around(target_pos)
                            drop_id = resolve_mining_drop(block_name, tool_id)
                            if drop_id is not None:
                                player_inventory.add_item(drop_id, 1)
                                update_held_item()
                elif mining_session.active:
                    mining_session.reset()
            elif mining_session.active:
                mining_session.reset()

        vis = compute_block_break_visual(
            target_pos,
            mining_active=mining_session.active,
            progress=mine_progress,
        )
        if block_outline is not None:
            block_outline.enabled = vis.show_outline
            if vis.show_outline:
                block_outline.position = Vec3(*vis.target_pos)
        if block_crack is not None:
            block_crack.enabled = vis.show_crack
            if vis.show_crack:
                block_crack.position = Vec3(*vis.target_pos)
                block_crack.color = color.rgba(*vis.overlay_rgba)
        if mine_bar_bg is not None and mine_bar_fg is not None:
            mine_bar_bg.enabled = vis.show_crack
            mine_bar_fg.enabled = vis.show_crack
            if vis.show_crack:
                mine_bar_fg.scale_x = max(0.001, 0.14 * vis.progress)

        with frame_profiler.stage("hud"):
            hud_vm.update_vitals(player_hp, player_max_hp)
            hud_vm.update_position(
                player.x, player.y, player.z,
                world_generator.get_biome(int(player.x), int(player.z)).display_name,
            )
            hud_vm.update_debug_stats(1.0 / max(dt, 1e-4), _rendered_chunk_count, len(chunks))

            snap = hud_vm.sync()
            if snap is not None:
                if "hotbar" in snap.changed_sections and hud_text is not None:
                    hud_text.text = f"[{snap.selected_slot + 1}] {snap.selected_label}"
                if "coords" in snap.changed_sections and coord_text is not None:
                    coord_text.text = snap.coords_label
                if "health" in snap.changed_sections:
                    update_hearts_hud()

            if perf_hud is not None and game_config.show_debug_hud:
                perf_hud.text = frame_profiler.report().format_hud_line()

def get_active_crafting_station():
    if player_inventory.has_item("crafting_table", 1):
        return CraftingStation.CRAFTING_TABLE
    return CraftingStation.HAND


def craft_recipe(recipe_id, times=1):
    station = get_active_crafting_station()
    result = CraftingEngine.craft(player_inventory, recipe_id, station=station, times=times)
    if result.success:
        audio_bus.emit("ui.craft")
        update_held_item()
        if player is not None:
            FloatingCombatText(
                f"CRAFTED {result.output_item_id.upper()} x{result.crafted_count}",
                player.position + Vec3(0, 1.8, 0),
                color.cyan,
                scale=1.4,
            )
    return result


def input(key):
    global selected_block_idx

    if key == 'escape':
        if menu_controller.screen == MenuScreen.TITLE:
            menu_controller.quit_app()
        else:
            menu_controller.handle_escape()
        return
    elif key == 'p':
        if menu_controller.screen in (MenuScreen.IN_GAME, MenuScreen.PAUSE):
            menu_controller.handle_escape()
        return

    if menu_controller.simulation_paused:
        return

    if key in ['1', '2', '3', '4', '5', '6', '7', '8', '9']:
        selected_block_idx = player_inventory.select_slot(int(key) - 1)
        update_held_item()
    elif key == 'scroll up':
        selected_block_idx = player_inventory.scroll_slot(-1)
        update_held_item()
    elif key == 'scroll down':
        selected_block_idx = player_inventory.scroll_slot(1)
        update_held_item()
    elif key == game_config.keybinds.get("inventory", "e"):
        is_open = menu_controller.toggle_inventory()
        hud_vm.set_inventory_open(is_open)
    elif key == game_config.keybinds.get("debug_hud", "f3"):
        new_state = not game_config.show_debug_hud
        config_manager.update(show_debug_hud=new_state)
        frame_profiler.enabled = new_state
        if perf_hud is not None:
            perf_hud.enabled = new_state
    elif key == 'c':
        station = get_active_crafting_station()
        craftable = CraftingEngine.list_craftable(player_inventory, station=station)
        if craftable:
            craft_recipe(craftable[0].recipe_id)
    elif key == 'f5':
        save_game()
        if player is not None:
            FloatingCombatText("SAVED!", player.position + Vec3(0, 1.8, 0), color.cyan, scale=1.5)
        
    if key == 'left mouse down':
        sel = player_inventory.selected_stack
        weapon = get_weapon_spec(sel.item_id if sel is not None else None)
        if not player_attack_cooldown.trigger(weapon.use_time):
            return
        arm_swing()

        block_hit = voxel_raycast(camera.world_position, camera.forward, max_distance=6.0, world_dict=chunk_store)
        mob_reach = min(weapon.reach, block_hit['distance']) if block_hit else weapon.reach
        hit_mob = find_melee_target(camera.world_position, camera.forward, mob_reach, active_mobs)

        if hit_mob:
            mob_pos = (hit_mob.x, hit_mob.y, hit_mob.z)
            kb_dir = (camera.forward.x, camera.forward.y, camera.forward.z)
            result = resolve_weapon_attack(weapon, hit_mob.defense, kb_dir, hit_mob.knockback_resist)
            hit_mob.take_damage(result.damage, camera.forward)
            audio_bus.emit("combat.hit", position=mob_pos)
            return

        if boss_manager.active_boss is not None and boss_entity is not None and boss_entity.enabled:
            if distance(camera.world_position, boss_entity.position) <= weapon.reach + 1.5:
                boss = boss_manager.active_boss
                kb_dir = (camera.forward.x, camera.forward.y, camera.forward.z)
                result = resolve_weapon_attack(weapon, boss.defense, kb_dir, 0.8)
                boss.apply_hit(result.damage)
                audio_bus.emit("combat.hit", position=(boss_entity.x, boss_entity.y, boss_entity.z))
                FloatingCombatText(f"-{result.damage}", boss_entity.position + Vec3(0, 1.5, 0), color.gold, scale=1.8)
                return
                
    elif key == 'right mouse down':
        sel = player_inventory.selected_stack
        if sel is not None and sel.item_id in ("suspicious_lens", "royal_gel_crown"):
            boss_id = "abyssal_watcher" if sel.item_id == "suspicious_lens" else "gelatinous_monarch"
            boss, banner = boss_manager.summon(
                boss_id,
                (player.x, player.y, player.z),
                is_night=day_cycle.snapshot().is_night,
                inventory=player_inventory,
                consume_item=True,
                difficulty=game_config.difficulty,
            )
            if banner and player is not None:
                FloatingCombatText(banner, player.position + Vec3(0, 2.2, 0), color.gold, scale=1.8)
            if boss is not None:
                audio_bus.emit("boss.roar", position=(player.x, player.y, player.z))
            update_held_item()
            return
        arm_swing()
        hit = voxel_raycast(camera.world_position, camera.forward, max_distance=6.0, world_dict=chunk_store)
        if hit:
            norm = hit['normal']
            place_pos = (
                hit['block'][0] + norm[0],
                hit['block'][1] + norm[1],
                hit['block'][2] + norm[2]
            )
            place_block = player_inventory.selected_block
            if place_block is not None and can_place_block_at(place_pos, player):
                set_block(*place_pos, place_block)
                audio_bus.emit("block.place", position=place_pos)
                player_inventory.consume_selected(1)
                rebuild_chunks_around(place_pos)
                update_held_item()

# ---------------------------------------------------------
# 9. UI & Runtime Bootstrap
# ---------------------------------------------------------

def _init_hud_and_atmosphere() -> None:
    """Create skybox, lighting, HUD overlays, health hearts, and held item viewmodel."""
    global hurt_vignette, sky_box, held_item, hud_text, coord_text, time_hud, perf_hud, pause_overlay, _hud_root
    global block_outline, block_crack, mine_bar_bg, mine_bar_fg
    global boss_entity, boss_bar_bg, boss_bar_fg, boss_bar_text
    global _last_sky_rgb, _last_time_hud_text, _last_coord_text, _last_shader_ambient

    _last_sky_rgb = None
    _last_time_hud_text = ""
    _last_coord_text = ""
    _last_shader_ambient = None

    block_outline = Entity(model='cube', wireframe=True, color=color.black90, scale=1.006, enabled=False)
    block_crack = Entity(model='cube', color=color.clear, scale=1.01, enabled=False)
    block_crack.set_transparency(True)
    mine_bar_bg = Entity(parent=camera.ui, model='quad', color=color.black90, scale=(0.145, 0.014), position=(0, -0.055), z=-0.2, enabled=False)
    mine_bar_fg = Entity(parent=camera.ui, model='quad', color=color.orange, scale=(0.14, 0.009), position=(0, -0.055), z=-0.21, enabled=False)

    boss_entity = Entity(model='cube', color=color.red, scale=(2.5, 2.5, 2.5), enabled=False)
    boss_bar_bg = Entity(parent=camera.ui, model='quad', color=color.black90, scale=(0.46, 0.026), position=(0, 0.42), z=-0.2, enabled=False)
    boss_bar_fg = Entity(parent=camera.ui, model='quad', color=color.red, scale=(0.45, 0.018), position=(0, 0.42), z=-0.21, enabled=False)
    boss_bar_text = Text(text="", origin=(0, 0), position=(0, 0.455), scale=1.1, color=color.gold, enabled=False)

    hurt_vignette = Entity(parent=camera.ui, model='quad', color=color.clear, scale=(2, 2), enabled=False)

    _hud_root = Entity(parent=camera.ui, enabled=True)

    hearts_fg.clear()
    for i in range(5):
        h_pos = window.top_right + Vec2(-0.32 + i * 0.045, -0.085)
        h_bg = Entity(parent=_hud_root, model='quad', color=color.black90, scale=(0.036, 0.036), position=h_pos)
        h_fg = Entity(parent=h_bg, model='quad', color=color.red, scale=(0.82, 0.82), z=-0.01)
        Entity(parent=h_fg, model='quad', color=color.white, scale=(0.28, 0.28), position=(-0.24, 0.24, -0.01))
        hearts_fg.append(h_fg)

    sky_box = Sky(texture=None, color=sky_color_day)
    scene.fog_color = sky_color_day
    scene.fog_density = (45, 85)
    window.color = sky_color_day

    # Atmospheric directional lighting & ambient fill (shadows=False to prevent edge acne & shadow distortion)
    DirectionalLight(parent=scene, rotation=(45, -45, 0), color=color.rgba(0.85, 0.85, 0.85, 1), shadows=False)
    AmbientLight(parent=scene, color=color.rgba(0.55, 0.55, 0.55, 1))

    held_item = Entity(
        parent=camera.ui,
        texture=atlas,
        position=Vec2(0.6, -0.4),
        rotation=Vec3(15, -30, 10),
        scale=0.18,
        double_sided=False,
    )

    window.fps_counter.enabled = True
    window.title = "Mineria: Minecraft World + Terraria Entities"
    window.borderless = False

    Text(parent=_hud_root, text="MINERIA", position=window.top_left + Vec2(0.04, -0.04), scale=1.8, color=color.white)
    hud_text = Text(parent=_hud_root, text="", position=window.top_left + Vec2(0.04, -0.09), scale=1.2, color=color.yellow)
    coord_text = Text(parent=_hud_root, text="", position=window.top_left + Vec2(0.04, -0.14), scale=1.0, color=color.azure)
    time_hud = Text(parent=_hud_root, text="", position=window.top_left + Vec2(0.04, -0.19), scale=1.0, color=color.light_gray)
    perf_hud = Text(
        parent=_hud_root,
        text="",
        position=window.top_left + Vec2(0.04, -0.24),
        scale=0.85,
        color=color.lime,
        enabled=game_config.show_debug_hud,
    )
    pause_overlay = Text(
        text="PAUSED (Press P to Resume)",
        origin=(0, 0),
        scale=2.0,
        color=color.white,
        enabled=False,
    )

    Text(parent=_hud_root, text="Terraria Health:", position=window.top_right + Vec2(-0.34, -0.025), scale=1.0, color=color.white)
    Text(parent=_hud_root, text="WASD: Move | Shift: Sprint | Ctrl: Sneak | 1-9: Hotbar | LMB: Mine/Hit | RMB: Place", position=window.bottom_left + Vec2(0.04, 0.045), scale=0.85, color=color.light_gray)
    Text(parent=_hud_root, text="E: Inventory & Craft | C: Quick Craft | ESC / P: Pause | F3: FPS | F5: Save", position=window.bottom_left + Vec2(0.04, 0.082), scale=0.85, color=color.white)
    _init_menu_ui()


def save_game(world_name="Default World"):
    if player is None:
        return
    meta = WorldMetadata(
        world_name=world_name,
        seed=seed_val,
        generator_version=world_generator.generator_version,
        time_of_day=time_of_day,
        spawn_position=(player.x, player.y, player.z),
    )
    chunks_to_write = dirty_chunks if save_manager.metadata_path.exists() else None
    written = save_manager.save_world(meta, chunk_store, dirty_chunks=chunks_to_write)
    dirty_chunks.clear()

    p_state = PlayerState(
        position=(player.x, player.y, player.z),
        rotation_y=player.rotation_y,
        camera_pitch=player.camera_pivot.rotation_x,
        hp=player_hp,
        max_hp=player_max_hp,
        defense=player_defense,
        inventory=player_inventory,
    )
    save_player_state(ACTIVE_WORLD_DIR, p_state)
    logger.info("Saved world (%d chunks) and player state to %s", written, ACTIVE_WORLD_DIR)


def unload_world() -> None:
    """Destroy all active world entities and clear chunk/entity state for Title or reload."""
    global player
    for coord in list(chunks.keys()):
        c = chunks.pop(coord, None)
        if c is not None:
            destroy(c.entity)
    for coord in list(fluid_chunks.keys()):
        fc = fluid_chunks.pop(coord, None)
        if fc is not None:
            destroy(fc)
    for mob in list(active_mobs):
        active_mobs.remove(mob)
        destroy(mob)
    for drop in list(active_drops):
        active_drops.remove(drop)
        destroy(drop)
    if player is not None:
        if getattr(player, "cursor", None) is not None:
            destroy(player.cursor)
        camera.parent = scene
        destroy(player)
        player = None
    if hasattr(chunk_store, "clear"):
        chunk_store.clear()
    elif hasattr(chunk_store, "columns"):
        chunk_store.columns.clear()
    generated_chunks.clear()
    dirty_chunks.clear()
    light_engine.columns.clear()
    for q_name in ("_sky_add", "_sky_rem", "_block_add", "_block_rem"):
        if hasattr(light_engine, q_name):
            getattr(light_engine, q_name).clear()
    for q_name in ("_gen_queue", "_mesh_priorities", "_evict_queue", "_evict_set"):
        if hasattr(mesh_scheduler, q_name):
            getattr(mesh_scheduler, q_name).clear()
    if hasattr(chunk_lifecycle, "_records"):
        chunk_lifecycle._records.clear()


def load_saved_world_into_store():
    """Returns (WorldMetadata, PlayerState | None) if a valid save exists, else (None, None)."""
    global world_generator, seed_val, time_of_day
    if not save_manager.metadata_path.exists():
        return None, None
    try:
        meta, _ = save_manager.load_world(chunk_store)
        seed_val = meta.seed
        world_generator = WorldGenerator(seed=meta.seed)
        game_session.generator = world_generator
        time_of_day = meta.time_of_day
        day_cycle.time_of_day = meta.time_of_day
        for coord in chunk_store.columns:
            generated_chunks.add(coord)
            light_engine.initialize_chunk(coord[0], coord[1])
        try:
            p_state = load_player_state(ACTIVE_WORLD_DIR)
        except SaveCorruptionError:
            p_state = None
        return meta, p_state
    except SaveCorruptionError as exc:
        logger.error("Failed to load save at %s: %s", ACTIVE_WORLD_DIR, exc)
        return None, None


def _init_initial_world(load_existing: bool = False) -> None:
    """Generate or load starting chunks, spawn player controller, and spawn initial slimes."""
    global player, last_cx, last_cz, player_chunk, player_hp, player_max_hp

    meta, p_state = load_saved_world_into_store() if load_existing else (None, None)

    for cz in range(-RENDER_DISTANCE, RENDER_DISTANCE + 1):
        for cx in range(-RENDER_DISTANCE, RENDER_DISTANCE + 1):
            generate_chunk_data(cx, cz)

    if p_state is not None:
        spawn_x, spawn_y, spawn_z = p_state.position
        player_hp = p_state.hp
        player_max_hp = p_state.max_hp
    else:
        spawn_x, surface_y, spawn_z = find_safe_spawn(0, 0)
        spawn_y = surface_y + 0.5

    for dz in range(-RENDER_DISTANCE, RENDER_DISTANCE + 1):
        for dx in range(-RENDER_DISTANCE, RENDER_DISTANCE + 1):
            coord = (dx, dz)
            c = Chunk(coord[0], coord[1])
            chunks[coord] = c
            c.build_mesh()

    player = VoxelPlayerController(position=Vec3(spawn_x, spawn_y, spawn_z))
    if p_state is not None:
        player.rotation_y = p_state.rotation_y
        player.camera_pivot.rotation_x = p_state.camera_pitch
    last_cx, last_cz = get_chunk_coord(player.x, player.z)
    player_chunk = (last_cx, last_cz)
    update_frustum_culling()

    if game_config.difficulty != "peaceful":
        s1_y = get_terrain_height(spawn_x + 7, spawn_z + 5)
        Slime(is_green=False, position=Vec3(spawn_x + 7, s1_y + 1.0, spawn_z + 5))
        s2_y = get_terrain_height(spawn_x - 8, spawn_z + 6)
        Slime(is_green=True, position=Vec3(spawn_x - 8, s2_y + 1.0, spawn_z + 6))

    update_held_item()
    update_hearts_hud()


def bootstrap(start_in_menu: bool = False) -> None:
    """Initialize the Ursina runtime, atmosphere, HUD, and starting world once."""
    global _bootstrapped, app, atlas, chunk_tile_array, chunk_tiling_shader
    if _bootstrapped:
        return

    app = Ursina()
    application.asset_folder = PROJECT_DIR

    atlas = load_texture('mineria_atlas.png')
    if atlas:
        atlas.filtering = False
    else:
        logger.error("Primary texture atlas 'mineria_atlas.png' could not be loaded.")

    chunk_tile_array = load_atlas_texture_array(PROJECT_DIR / 'mineria_atlas.png')
    chunk_tiling_shader = create_voxel_tiling_shader()

    logger.info("Initializing dynamic Minecraft world + Terraria entities...")
    audio_bus.subscribe(_play_ursina_audio)
    _init_hud_and_atmosphere()
    if start_in_menu:
        menu_controller._reset_to(MenuScreen.TITLE)
        _render_menu_overlay(menu_controller.poll_snapshot(force=True))
    else:
        _init_initial_world()
    _bootstrapped = True


def main() -> None:
    """Bootstrap engine subsystems and start the interactive Ursina main loop at the Main Menu."""
    bootstrap(start_in_menu=True)
    logger.info("Mineria Engine loaded! Starting at Main Menu.")
    app.run()


if __name__ == '__main__':
    main()
