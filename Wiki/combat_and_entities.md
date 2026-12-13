# Combat and Entities

Mineria's combat and enemy layer recreates **Terraria 1.4.0.5**-style action-survival mechanics from scratch—combining pure-Python damage and knockback math in `mineria/entities/combat.py` with data-driven `MobSpec` entities in `Mineria.py`.

## Pure-Python Combat Math (`mineria/entities/combat.py`)

### `CombatStats`

A dataclass encapsulating an entity's combat attributes: `max_hp`, `current_hp`, `defense`, `base_damage`, `knockback_resist` (`0.0` = full knockback, `1.0` = immune), and `invincible_frames`.

### Flat-Defense Damage Mitigation

`calculate_damage_mitigation(raw_damage, defense, defense_factor=0.5, minimum_damage=1)`:

```python
reduction = math.floor(defense * defense_factor)
mitigated = max(minimum_damage, int(raw_damage - reduction))
```

- **Normal mode (`defense_factor = 0.5`):** Every 2 points of defense reduce incoming damage by 1.
- **Expert (`0.75`) and Master (`1.0`):** Supported directly via `defense_factor`.
- **Minimum damage floor:** Every valid hit deals at least `minimum_damage` (default `1`).

### Knockback Resistance

`calculate_knockback(direction, force, knockback_resist)` normalizes the 3D direction vector and scales the impulse by `force * max(0.0, 1.0 - knockback_resist)`, returning `(0.0, 0.0, 0.0)` for zero-length vectors.

## Player Combat, Melee Occlusion & I-Frames

- **Player vitals:** `player_max_hp = 100`, `player_defense = 4`, rendered as a 5-heart Terraria-style HUD (`update_hearts_hud`: red full heart, orange partial heart, dark gray empty heart).
- **Invulnerability frames:** `damage_player(raw_damage, kb_direction)` checks `player_iframe_timer > 0` before applying damage. On hit, it applies `calculate_damage_mitigation`, grants **0.65 seconds** of i-frames, triggers a red hurt vignette, spawns red `FloatingCombatText`, and applies horizontal knockback (`force = 5.5`, `knockback_resist = 0.1`) plus an upward hop (`player.vy = 4.0`). Reaching `0 HP` invokes `respawn_player()`.
- **Wall-occluded melee targeting (`find_melee_target`):** On left-click, the engine first runs `voxel_raycast(..., max_distance=6.0)` and clamps melee reach to `min(4.8, block_hit['distance'])` so players cannot strike mobs through solid walls.
- **Melee hits & crits:** Player attacks deal `weapon_damage = 14` with a **15% critical hit chance** (`1.5×` mitigated damage, gold `"CRIT!"` combat text), apply directional knockback (`force = 6.0` plus `3.2 * (1 - kb_resist)` vertical lift), flash the mob red for `0.14s`, and reveal its color-coded billboard health bar.

## Data-Driven Enemy Architecture (`MobSpec` & `TerrariaMob`)

Enemy stats are declared using an immutable `@dataclass(frozen=True)` configuration object:

```python
@dataclass(frozen=True)
class MobSpec:
    net_id: int
    name: str
    max_hp: int
    damage: int
    defense: int
    kb_resist: float
    drop_item: str
    foot_offset: float = 0.5
    mob_radius: float = 0.35
```

`TerrariaMob` consumes a `MobSpec` and provides shared damage handling (`take_damage`), death particle bursts and loot spawning (`die` -> `TerrariaDrop`), ground snapping (`check_ground_collision`), and separated-axis voxel collision (`_hits_solid`, `move_horizontal_with_collision`) directly against `chunk_store`.

## Active Enemy Roster & AI Behaviors

| Enemy | `net_id` | Max HP | Damage | Defense | KB Resist | Drop | AI Archetype |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- | :--- |
| **Green Slime** | `-3` | 14 | 6 | 0 | `0.0` | Gel | `AI_001_Slimes` — daytime ground hopper with squash/stretch |
| **Blue Slime** | `1` | 25 | 7 | 2 | `0.2` | Gel | `AI_001_Slimes` — daytime ground hopper with squash/stretch |
| **Demon Eye** | `2` | 60 | 18 | 2 | `0.2` | Lens | `AI_002_FloatingEye` — nocturnal flying orbiter & swooper |
| **Zombie** | `3` | 45 | 14 | 6 | `0.5` | Copper Coin | `AI_003_Fighter` — nocturnal walker with 1-block obstacle jump |

### Day/Night Spawning

`update_day_night()` advances `time_of_day` (`day_cycle_speed = 0.005`) and updates sky/fog colors, while `update_mob_spawner()` spawns daytime slimes and nocturnal zombies/demon eyes around the player up to the active mob cap.
