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
from mineria.rendering.atlas_shader import create_voxel_tiling_shader, load_atlas_texture_array
from mineria.rendering.mesh_builder import build_chunk_mesh_greedy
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

player_inventory = create_starter_inventory()
selected_block_idx = player_inventory.selected_slot
mining_session = MiningSession()

def rgb255(r, g, b, a=1.0):
    return color.rgba(r / 255.0, g / 255.0, b / 255.0, a if a <= 1.0 else a / 255.0)

# ---------------------------------------------------------
# 2. Optimized Voxel World & Chunk Engine (Coordinates from mineria.world.coordinates)
# ---------------------------------------------------------
RENDER_DISTANCE = 4     # Dynamic 9x9 chunk world with camera frustum culling

chunk_store = ChunkStore()
world = WorldView(chunk_store)
set_default_world(chunk_store)
chunks = {}
generated_chunks = set()
chunk_build_queue = []  # Time-sliced queue for background chunk generation
queued_chunk_set = set()
SAVES_ROOT = PROJECT_DIR / "saves"
ACTIVE_WORLD_DIR = SAVES_ROOT / "default"
save_manager = WorldSaveManager(ACTIVE_WORLD_DIR)
dirty_chunks = set()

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

seed_val = random.randint(1000, 99999)
noise_base = FastPerlin2D(octaves=2, seed=seed_val)
noise_detail = FastPerlin2D(octaves=4, seed=seed_val + 1)
tree_noise = FastPerlin2D(octaves=2, seed=seed_val + 2)

def set_block(x, y, z, block):
    chunk_store.set_block(x, y, z, block)
    dirty_chunks.add(get_chunk_coord(x, z))

def del_block(x, y, z):
    chunk_store.del_block(x, y, z)
    dirty_chunks.add(get_chunk_coord(x, z))

_terrain_height_cache = {}

def get_terrain_height(x, z):
    key = (x, z)
    h = _terrain_height_cache.get(key)
    if h is None:
        base_h = noise_base.noise2d(x / 48.0, z / 48.0) * 8
        detail_h = noise_detail.noise2d(x / 18.0, z / 18.0) * 3
        h = math.floor(base_h + detail_h) + 6
        _terrain_height_cache[key] = h
    return h

def generate_chunk_data(cx, cz):
    if (cx, cz) in generated_chunks:
        return

    touched_neighbors = set()
    col = chunk_store.get_or_create_column(cx, cz)
    col_set = col.set_local
    get_bid = chunk_store.get_block_id
    get_h = get_terrain_height
    t_noise = tree_noise

    def _place_leaf(bx, by, bz):
        if get_bid(bx, by, bz) == 0:
            chunk_store.set_block(bx, by, bz, 'leaves')
            nc = get_chunk_coord(bx, bz)
            if nc != (cx, cz):
                touched_neighbors.add(nc)

    x_start = cx * CHUNK_SIZE
    z_start = cz * CHUNK_SIZE

    for lz in range(CHUNK_SIZE):
        z = z_start + lz
        for lx in range(CHUNK_SIZE):
            x = x_start + lx
            h = get_h(x, z)

            # Surface layers (direct chunk-local bytearray writes)
            col_set(lx, h, lz, _ID_GRASS)
            col_set(lx, h - 1, lz, _ID_DIRT)
            col_set(lx, h - 2, lz, _ID_DIRT)

            # Solid underground strata (Bedrock, Stone & Ores) - NO swiss cheese holes!
            for y in range(-8, h - 2):
                if y == -8:
                    col_set(lx, y, lz, _ID_BEDROCK)
                    continue

                hval = (x * 73856093 ^ y * 19349663 ^ z * 83492791) & 0xFFFFFF
                ore_roll = hval % 1000
                if y < -5 and ore_roll < 15:
                    col_set(lx, y, lz, _ID_DIAMOND_ORE)
                elif y < -2 and ore_roll < 35:
                    col_set(lx, y, lz, _ID_GOLD_ORE)
                elif y < h - 4 and ore_roll < 90:
                    col_set(lx, y, lz, _ID_IRON_ORE)
                elif ore_roll < 170:
                    col_set(lx, y, lz, _ID_COAL_ORE)
                else:
                    col_set(lx, y, lz, _ID_STONE)

            # Oak trees (sample cell center so 2-octave lattice corners never zero out on x%6==0)
            if x % 6 == 0 and z % 6 == 0:
                if t_noise.noise2d((x + 3.0) / 12.0, (z + 3.0) / 12.0) > 0.16:
                    trunk_height = 4
                    for th in range(1, trunk_height + 1):
                        col_set(lx, h + th, lz, _ID_WOOD)
                    top_y = h + trunk_height
                    for ox in range(-2, 3):
                        for oz in range(-2, 3):
                            for ly in range(top_y - 1, top_y + 1):
                                if abs(ox) == 2 and abs(oz) == 2:
                                    continue
                                _place_leaf(x + ox, ly, z + oz)
                    for ox in range(-1, 2):
                        for oz in range(-1, 2):
                            _place_leaf(x + ox, top_y + 1, z + oz)
                    col_set(lx, top_y + 2, lz, _ID_LEAVES)

    generated_chunks.add((cx, cz))
    for nc in touched_neighbors:
        if nc in chunks and chunks[nc].has_mesh:
            chunks[nc].build_mesh()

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
        Emits packed p3f,c4f,t3f buffers tiled via Texture2DArray + GLSL shader.
        """
        packed = build_chunk_mesh_greedy(self.cx, self.cz, chunk_store)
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

def update_active_chunks():
    """
    Zero-Rebuild Chunk Manager:
    When crossing chunk borders, existing chunks in memory are NEVER rebuilt (saving 2+ seconds).
    Newly discovered horizon chunks are pushed to a background streaming queue (0ms hitch).
    """
    global player_chunk
    curr_cx, curr_cz = get_chunk_coord(player.x, player.z) if player is not None else (0, 0)
    player_chunk = (curr_cx, curr_cz)
    
    newly_needed = []
    
    for dz in range(-RENDER_DISTANCE, RENDER_DISTANCE + 1):
        for dx in range(-RENDER_DISTANCE, RENDER_DISTANCE + 1):
            coord = (curr_cx + dx, curr_cz + dz)
            if coord not in chunks:
                chunks[coord] = Chunk(coord[0], coord[1])
                newly_needed.append(coord)
            elif not chunks[coord].has_mesh:
                newly_needed.append(coord)
            
    # Sort newly needed chunks by distance from player (closest first)
    newly_needed.sort(key=lambda c: (c[0] - curr_cx)**2 + (c[1] - curr_cz)**2)
    for coord in newly_needed:
        if coord not in queued_chunk_set:
            queued_chunk_set.add(coord)
            chunk_build_queue.append(coord)
                
    update_frustum_culling(force=True)

chunk_stream_cooldown = 0

def process_chunk_queue(max_per_frame=1):
    """Time-sliced chunk builder: smoothly paces chunk generation across frames to ensure smooth 60 FPS."""
    global chunk_build_queue, queued_chunk_set, chunk_stream_cooldown, _last_cull_state
    if not chunk_build_queue or player is None:
        return
        
    chunk_stream_cooldown += 1
    if chunk_stream_cooldown % 2 != 0:
        return
        
    curr_cx, curr_cz = player_chunk
    chunk_build_queue.sort(key=lambda c: (c[0] - curr_cx)**2 + (c[1] - curr_cz)**2)
    
    built = 0
    while chunk_build_queue and built < max_per_frame:
        coord = chunk_build_queue.pop(0)
        queued_chunk_set.discard(coord)
        
        # Discard if chunk drifted outside render distance
        if max(abs(coord[0] - curr_cx), abs(coord[1] - curr_cz)) > RENDER_DISTANCE + 1:
            continue
            
        generate_chunk_data(coord[0], coord[1])
        if coord in chunks and not chunks[coord].has_mesh:
            chunks[coord].build_mesh()
            built += 1
    if built > 0:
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
        if self.is_dead or player is None:
            return
            
        dt = min(time.dt, 0.05)
        # Orient horizontally toward the player so its face is clearly looking at the player
        self.look_at_2d(player.position, 'y')
            
        if self.hurt_timer > 0:
            self.hurt_timer -= dt
            if self.hurt_timer <= 0:
                self.color = self.base_color
                
        self.velocity.y -= 18.0 * dt
        self.y += self.velocity.y * dt
        drag = max(0.0, 1.0 - 2.5 * dt)
        self.velocity.x *= drag
        self.velocity.z *= drag
        
        on_ground = self.check_ground_collision()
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
        if self.is_dead or player is None:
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
        if self.is_dead or player is None:
            return
            
        dt = min(time.dt, 0.05)
        if self.hurt_timer > 0:
            self.hurt_timer -= dt
            if self.hurt_timer <= 0:
                self.color = self.base_color
                
        self.velocity.y -= 18.0 * dt
        
        dist = distance_2d(self.position, player.position)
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
            
        self.y += self.velocity.y * dt
        on_ground = self.check_ground_collision()
        
        if on_ground and dist < 24.0:
            next_x = int(round(self.x + self.velocity.x * 0.3))
            next_y = int(math.floor(self.y - self.foot_offset + 1.0))
            next_z = int(round(self.z + self.velocity.z * 0.3))
            if chunk_store.get_block_id(next_x, next_y, next_z) != 0:
                self.velocity.y = 5.8

        self.move_horizontal_with_collision(dt)
                
        if distance(self.position, player.position) < 1.4:
            damage_player(self.damage, (player.position - self.position).normalized())


# ---------------------------------------------------------
# 5. Player Health, Combat & Terraria HUD
# ---------------------------------------------------------
player_max_hp = 100
player_hp = 100
player_defense = 4
player_iframe_timer = 0.0
player_equipment = EquipmentLoadout()
player_attack_cooldown = AttackCooldown()
player_iframes = InvulnerabilityTracker(default_duration=0.65)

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

def update_day_night():
    global time_of_day, _last_sky_rgb, _last_time_hud_text
    dt = min(time.dt, 0.05)
    time_of_day = (time_of_day + dt * day_cycle_speed) % 1.0
    
    if 0.15 <= time_of_day < 0.45:
        sky_rgb = (135, 206, 235)
        period_name = "DAY"
    elif 0.45 <= time_of_day < 0.55:
        t = (time_of_day - 0.45) / 0.1
        sky_rgb = (int(135 + t * 95), int(206 - t * 116), int(235 - t * 175))
        period_name = "SUNSET"
    elif 0.55 <= time_of_day < 0.85:
        sky_rgb = (18, 22, 42)
        period_name = "NIGHT"
    else:
        t = (time_of_day - 0.85) / 0.3 if time_of_day >= 0.85 else (time_of_day + 0.15) / 0.3
        sky_rgb = (int(18 + t * 117), int(22 + t * 184), int(42 + t * 193))
        period_name = "DAWN"
        
    if sky_rgb != _last_sky_rgb:
        _last_sky_rgb = sky_rgb
        current_sky = rgb255(*sky_rgb)
        sky_box.color = current_sky
        scene.fog_color = current_sky
        window.color = current_sky

    new_time_text = f"Time: {period_name} ({int(time_of_day * 24):02d}:00)"
    if new_time_text != _last_time_hud_text:
        _last_time_hud_text = new_time_text
        time_hud.text = new_time_text

spawn_cooldown = 2.0

def update_mob_spawner():
    global spawn_cooldown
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
        self.mouse_sensitivity = Vec2(40, 40)
        
        self.vy = 0.0
        self.kb_vx = 0.0
        self.kb_vz = 0.0
        self.grounded = True
        self.jump_impulse = 8.2
        
        self.cursor = Entity(parent=camera.ui, model='quad', color=color.white, scale=0.012)
        
        for key, value in kwargs.items():
            setattr(self, key, value)

    def is_colliding(self, px, py, pz):
        min_bx = int(math.floor(px - self.radius + 0.5))
        max_bx = int(math.floor(px + self.radius + 0.5))
        min_bz = int(math.floor(pz - self.radius + 0.5))
        max_bz = int(math.floor(pz + self.radius + 0.5))
        min_by = int(math.floor(py + 0.02 + 0.5))
        max_by = int(math.floor(py + self.height - 0.02 + 0.5))
        
        get_bid = chunk_store.get_block_id
        for bx in range(min_bx, max_bx + 1):
            for bz in range(min_bz, max_bz + 1):
                for by in range(min_by, max_by + 1):
                    if get_bid(bx, by, bz) != 0:
                        return True
        return False

    def _update_mouse_look(self):
        self.rotation_y += mouse.velocity[0] * self.mouse_sensitivity[1]
        self.camera_pivot.rotation_x = clamp(
            self.camera_pivot.rotation_x - mouse.velocity[1] * self.mouse_sensitivity[0],
            -89, 89
        )

    def _update_horizontal_movement(self, dt):
        rot_rad = math.radians(self.rotation_y)
        sin_r, cos_r = math.sin(rot_rad), math.cos(rot_rad)
        fwd = Vec3(sin_r, 0, cos_r)
        rgt = Vec3(cos_r, 0, -sin_r)

        move_dir = Vec3(0, 0, 0)
        if held_keys['w']: move_dir += fwd
        if held_keys['s']: move_dir -= fwd
        if held_keys['d']: move_dir += rgt
        if held_keys['a']: move_dir -= rgt

        move_vx = 0.0
        move_vz = 0.0
        has_move_input = move_dir.length_squared() > 0
        if has_move_input:
            move_dir = move_dir.normalized()
            move_vx = move_dir.x * self.speed
            move_vz = move_dir.z * self.speed

        dx = (move_vx + self.kb_vx) * dt
        dz = (move_vz + self.kb_vz) * dt

        if abs(dx) > 1e-6:
            if not self.is_colliding(self.x + dx, self.y, self.z):
                self.x += dx
            elif has_move_input and self.grounded and not self.is_colliding(self.x + dx, self.y + 1.05, self.z) and not self.is_colliding(self.x, self.y + 1.05, self.z):
                self.y += 1.0
                self.x += dx
            else:
                self.kb_vx = 0.0

        if abs(dz) > 1e-6:
            if not self.is_colliding(self.x, self.y, self.z + dz):
                self.z += dz
            elif has_move_input and self.grounded and not self.is_colliding(self.x, self.y + 1.05, self.z + dz) and not self.is_colliding(self.x, self.y + 1.05, self.z):
                self.y += 1.0
                self.z += dz
            else:
                self.kb_vz = 0.0

        decay = max(0.0, 1.0 - 8.0 * dt)
        self.kb_vx *= decay
        self.kb_vz *= decay

    def _update_vertical_physics(self, dt):
        self.vy -= 22.0 * dt
        self.vy = max(self.vy, -32.0)
        new_y = self.y + self.vy * dt

        if self.vy <= 0:
            min_bx = int(math.floor(self.x - self.radius + 0.5))
            max_bx = int(math.floor(self.x + self.radius + 0.5))
            min_bz = int(math.floor(self.z - self.radius + 0.5))
            max_bz = int(math.floor(self.z + self.radius + 0.5))

            highest_surface = -999.0
            start_by = int(math.floor(self.y + 0.5))
            end_by = int(math.floor(new_y - 0.2 + 0.5))

            get_bid = chunk_store.get_block_id
            for bx in range(min_bx, max_bx + 1):
                for bz in range(min_bz, max_bz + 1):
                    for by in range(start_by, end_by - 1, -1):
                        if get_bid(bx, by, bz) != 0:
                            surf = by + 0.5
                            if surf > highest_surface:
                                highest_surface = surf

            if highest_surface > -990.0 and new_y <= highest_surface:
                self.y = highest_surface
                self.vy = 0.0
                self.grounded = True
                self.air_time = 0.0
            else:
                self.y = new_y
                self.grounded = False
                self.air_time += dt
        else:
            if self.is_colliding(self.x, new_y, self.z):
                self.vy = 0.0
            else:
                self.y = new_y
                self.grounded = False
                self.air_time += dt

    def update(self):
        dt = min(time.dt, 0.05)
        self._update_mouse_look()
        self._update_horizontal_movement(dt)
        self._update_vertical_physics(dt)

    def input(self, key):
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

def update():
    global last_cx, last_cz, player_iframe_timer, _last_coord_text
    
    dt = min(time.dt, 0.05)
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
        
    curr_cx, curr_cz = get_chunk_coord(player.x, player.z)
    if (curr_cx, curr_cz) != (last_cx, last_cz):
        last_cx, last_cz = curr_cx, curr_cz
        update_active_chunks()
    else:
        process_chunk_queue(max_per_frame=1)
        update_frustum_culling(force=False)
    update_day_night()
    update_mob_spawner()

    if held_keys['left mouse'] and player is not None:
        block_hit = voxel_raycast(camera.world_position, camera.forward, max_distance=6.0, world_dict=chunk_store)
        if block_hit:
            target_pos = block_hit['block']
            block_name = chunk_store.get_block_name(*target_pos)
            sel = player_inventory.selected_stack
            tool_id = sel.item_id if sel is not None else None
            if block_name is not None:
                broken, _progress = mining_session.tick(dt, target_pos, block_name, tool_id)
                if broken:
                    del_block(*target_pos)
                    rebuild_chunks_around(target_pos)
                    drop_id = resolve_mining_drop(block_name, tool_id)
                    if drop_id is not None:
                        player_inventory.add_item(drop_id, 1)
                        update_held_item()
        else:
            mining_session.reset()
    elif mining_session.active:
        mining_session.reset()

    new_coord_text = f"XYZ: {int(player.x)}, {int(player.y)}, {int(player.z)} | Chunks: {_rendered_chunk_count}/{len(chunks)} | Active Mobs: {len(active_mobs)}"
    if new_coord_text != _last_coord_text:
        _last_coord_text = new_coord_text
        coord_text.text = new_coord_text

def get_active_crafting_station():
    if player_inventory.has_item("crafting_table", 1):
        return CraftingStation.CRAFTING_TABLE
    return CraftingStation.HAND


def craft_recipe(recipe_id, times=1):
    station = get_active_crafting_station()
    result = CraftingEngine.craft(player_inventory, recipe_id, station=station, times=times)
    if result.success:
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
    
    if key in ['1', '2', '3', '4', '5', '6', '7', '8', '9']:
        selected_block_idx = player_inventory.select_slot(int(key) - 1)
        update_held_item()
    elif key == 'scroll up':
        selected_block_idx = player_inventory.scroll_slot(-1)
        update_held_item()
    elif key == 'scroll down':
        selected_block_idx = player_inventory.scroll_slot(1)
        update_held_item()
    elif key == 'c':
        station = get_active_crafting_station()
        craftable = CraftingEngine.list_craftable(player_inventory, station=station)
        if craftable:
            craft_recipe(craftable[0].recipe_id)
    elif key == 'f5':
        save_game()
        if player is not None:
            FloatingCombatText("SAVED!", player.position + Vec3(0, 1.8, 0), color.cyan, scale=1.5)
    elif key == 'escape':
        save_game()
        application.quit()
        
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
            kb_dir = (camera.forward.x, camera.forward.y, camera.forward.z)
            result = resolve_weapon_attack(weapon, hit_mob.defense, kb_dir, hit_mob.knockback_resist)
            hit_mob.take_damage(result.damage, camera.forward)
            return
                
    elif key == 'right mouse down':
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
                player_inventory.consume_selected(1)
                rebuild_chunks_around(place_pos)
                update_held_item()

# ---------------------------------------------------------
# 9. UI & Runtime Bootstrap
# ---------------------------------------------------------

def _init_hud_and_atmosphere() -> None:
    """Create skybox, lighting, HUD overlays, health hearts, and held item viewmodel."""
    global hurt_vignette, sky_box, held_item, hud_text, coord_text, time_hud
    global _last_sky_rgb, _last_time_hud_text, _last_coord_text

    _last_sky_rgb = None
    _last_time_hud_text = ""
    _last_coord_text = ""

    hurt_vignette = Entity(parent=camera.ui, model='quad', color=color.clear, scale=(2, 2), enabled=False)

    hearts_fg.clear()
    for i in range(5):
        h_pos = window.top_right + Vec2(-0.32 + i * 0.045, -0.07)
        h_bg = Entity(parent=camera.ui, model='quad', color=color.black90, scale=(0.036, 0.036), position=h_pos)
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

    Text(text="MINERIA", position=window.top_left + Vec2(0.04, -0.04), scale=1.8, color=color.white)
    hud_text = Text(text="", position=window.top_left + Vec2(0.04, -0.09), scale=1.2, color=color.yellow)
    coord_text = Text(text="", position=window.top_left + Vec2(0.04, -0.14), scale=1.0, color=color.azure)
    time_hud = Text(text="", position=window.top_left + Vec2(0.04, -0.19), scale=1.0, color=color.light_gray)

    Text(text="Terraria Health:", position=window.top_right + Vec2(-0.32, -0.035), scale=1.0, color=color.white)
    Text(text="1-9: Select Block | Left Click: Attack / Mine | Right Click: Place", position=window.bottom_left + Vec2(0.04, 0.04), scale=0.9, color=color.light_gray)
    Text(text="ESC: Quit", position=window.bottom_left + Vec2(0.04, 0.08), scale=0.8, color=color.dark_gray)


def save_game(world_name="Default World"):
    if player is None:
        return
    meta = WorldMetadata(
        world_name=world_name,
        seed=seed_val,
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


def load_saved_world_into_store():
    """Returns (WorldMetadata, PlayerState | None) if a valid save exists, else (None, None)."""
    if not save_manager.metadata_path.exists():
        return None, None
    try:
        meta, _ = save_manager.load_world(chunk_store)
        for coord in chunk_store.columns:
            generated_chunks.add(coord)
        try:
            p_state = load_player_state(ACTIVE_WORLD_DIR)
        except SaveCorruptionError:
            p_state = None
        return meta, p_state
    except SaveCorruptionError as exc:
        logger.error("Failed to load save at %s: %s", ACTIVE_WORLD_DIR, exc)
        return None, None


def _init_initial_world() -> None:
    """Generate starting chunks around origin, spawn player controller, and spawn initial slimes."""
    global player, last_cx, last_cz, player_chunk

    for cz in range(-RENDER_DISTANCE, RENDER_DISTANCE + 1):
        for cx in range(-RENDER_DISTANCE, RENDER_DISTANCE + 1):
            generate_chunk_data(cx, cz)

    spawn_x, surface_y, spawn_z = find_safe_spawn(0, 0)

    for dz in range(-RENDER_DISTANCE, RENDER_DISTANCE + 1):
        for dx in range(-RENDER_DISTANCE, RENDER_DISTANCE + 1):
            coord = (dx, dz)
            c = Chunk(coord[0], coord[1])
            chunks[coord] = c
            c.build_mesh()

    player = VoxelPlayerController(position=Vec3(spawn_x, surface_y + 0.5, spawn_z))
    last_cx, last_cz = get_chunk_coord(player.x, player.z)
    player_chunk = (last_cx, last_cz)
    update_frustum_culling()

    s1_y = get_terrain_height(spawn_x + 7, spawn_z + 5)
    Slime(is_green=False, position=Vec3(spawn_x + 7, s1_y + 1.0, spawn_z + 5))
    s2_y = get_terrain_height(spawn_x - 8, spawn_z + 6)
    Slime(is_green=True, position=Vec3(spawn_x - 8, s2_y + 1.0, spawn_z + 6))

    update_held_item()
    update_hearts_hud()


def bootstrap() -> None:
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
    _init_hud_and_atmosphere()
    _init_initial_world()
    _bootstrapped = True


def main() -> None:
    """Bootstrap engine subsystems and start the interactive Ursina main loop."""
    bootstrap()
    logger.info("Mineria Engine loaded! Minecraft generation + Terraria entities running.")
    app.run()


if __name__ == '__main__':
    main()
