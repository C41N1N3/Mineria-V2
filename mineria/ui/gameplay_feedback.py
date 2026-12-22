"""
Mineria Gameplay Feedback & UI Projection Helpers (UX-001, BOSS-005, AUDIO-001, LIGHT-009).

Pure-Python, zero-Ursina coordinators that translate engine state into ready-to-render
visual/audio descriptors for Mineria.py:
- Block targeting wireframe + 10-stage mining crack & progress bar state
- Material-aware block-break SFX routing mapped to BUILTIN_SOUNDS
- Live day/night + weather sky/fog/shader ambient tinting
- 36-slot Inventory Grid + Crafting strip projection from HudSnapshot
- 3D Boss visual & top-center HUD health bar projection from BossEncounterManager
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, List, Optional, Sequence, Tuple

from mineria.ui.hud_viewmodel import HudSnapshot

_WOOD_KEYWORDS = ("wood", "plank", "log", "leaves", "leaf", "craft", "bench", "chest", "torch")
_DIRT_KEYWORDS = ("dirt", "grass", "sand", "snow", "clay", "gravel", "mud")

_BOSS_VISUAL_STYLES = {
    "abyssal_watcher": ((1.8, 1.8, 1.8), (220, 45, 55), (255, 110, 40)),
    "gelatinous_monarch": ((2.4, 2.0, 2.4), (50, 150, 255), (140, 80, 255)),
}


@dataclass(frozen=True, slots=True)
class BlockBreakVisualState:
    """Visual state for the targeted block selection box and mining crack overlay."""

    target_pos: Optional[Tuple[int, int, int]]
    show_outline: bool
    show_crack: bool
    progress: float
    crack_stage: int
    overlay_rgba: Tuple[float, float, float, float]


@dataclass(frozen=True, slots=True)
class AtmosphereTint:
    """Combined day/night + weather tint for skybox, linear fog, and chunk u_sky_ambient."""

    sky_rgb: Tuple[int, int, int]
    fog_density: Tuple[float, float]
    shader_ambient: float


@dataclass(frozen=True, slots=True)
class InventoryCellView:
    """Formatted slot cell for the interactive 36-slot Inventory UI."""

    slot_index: int
    item_id: Optional[str]
    label: str
    count: int
    is_hotbar: bool
    is_selected: bool


@dataclass(frozen=True, slots=True)
class CraftOptionView:
    """Formatted craftable recipe button entry for the Inventory crafting strip."""

    recipe_id: str
    label: str
    output_item_id: str
    output_count: int


@dataclass(frozen=True, slots=True)
class BossRenderState:
    """3D entity transform & top-center Boss HUD bar state."""

    active: bool
    boss_id: str
    display_name: str
    position: Tuple[float, float, float]
    scale: Tuple[float, float, float]
    color_rgb: Tuple[int, int, int]
    hp: int
    max_hp: int
    hp_ratio: float
    phase_index: int
    total_phases: int
    is_enraged: bool


def compute_block_break_visual(
    target_pos: Optional[Tuple[int, int, int]],
    *,
    mining_active: bool,
    progress: float,
) -> BlockBreakVisualState:
    """Compute selection wireframe + 10-stage crack overlay state from raycast & mining progress."""
    if target_pos is None:
        return BlockBreakVisualState(
            target_pos=None,
            show_outline=False,
            show_crack=False,
            progress=0.0,
            crack_stage=0,
            overlay_rgba=(0.0, 0.0, 0.0, 0.0),
        )

    clamped = max(0.0, min(1.0, float(progress))) if mining_active else 0.0
    show_crack = mining_active and clamped > 0.005
    stage = min(9, int(clamped * 10.0)) if show_crack else 0
    alpha = round(0.14 + clamped * 0.64, 4) if show_crack else 0.0
    # Darken from warm charcoal to deep crack black as progress nears 1.0
    shade = round(max(0.04, 0.18 - clamped * 0.14), 4)
    return BlockBreakVisualState(
        target_pos=(int(target_pos[0]), int(target_pos[1]), int(target_pos[2])),
        show_outline=True,
        show_crack=show_crack,
        progress=clamped,
        crack_stage=stage,
        overlay_rgba=(shade, shade, shade, alpha),
    )


def block_break_sound_id(block_name: Optional[str]) -> str:
    """Map a block name to a verified SoundEventBus BUILTIN_SOUNDS break SFX id."""
    if not block_name:
        return "block.break.stone"
    low = block_name.lower()
    if any(k in low for k in _WOOD_KEYWORDS):
        return "block.break.wood"
    if any(k in low for k in _DIRT_KEYWORDS):
        return "block.break.dirt"
    return "block.break.stone"


def compute_atmosphere_tint(
    base_sky_rgb: Tuple[int, int, int],
    weather_snap: Optional[Any],
    sky_ambient: float,
) -> AtmosphereTint:
    """
    Blend day/night sky color with active weather intensity & lightning flash,
    and return tightened fog density + live chunk shader u_sky_ambient uniform.
    """
    r, g, b = int(base_sky_rgb[0]), int(base_sky_rgb[1]), int(base_sky_rgb[2])
    intensity = 0.0
    lightning = 0.0
    is_storm = False

    if weather_snap is not None:
        intensity = max(0.0, min(1.0, float(getattr(weather_snap, "intensity", 0.0))))
        lightning = max(0.0, min(1.0, float(getattr(weather_snap, "lightning_flash", 0.0))))
        kind = getattr(weather_snap, "kind", None)
        kind_val = getattr(kind, "value", str(kind or "")).lower()
        is_storm = "storm" in kind_val

    # Darken & slightly cool/desaturate sky during rain/storm
    darken = 1.0 - (0.38 if is_storm else 0.22) * intensity
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    desat = 0.35 * intensity
    rr = (r * (1.0 - desat) + lum * desat) * darken
    gg = (g * (1.0 - desat) + lum * desat) * darken
    bb = (b * (1.0 - desat) + (lum * 1.06) * desat) * darken

    # Brief lightning flash boost
    if lightning > 0.01:
        boost = lightning * 140.0
        rr = min(255.0, rr + boost)
        gg = min(255.0, gg + boost)
        bb = min(255.0, bb + boost * 1.05)

    sky_rgb = (
        max(0, min(255, int(round(rr)))),
        max(0, min(255, int(round(gg)))),
        max(0, min(255, int(round(bb)))),
    )

    # Tighten fog range in rain/storm
    fog_near = round(45.0 - (21.0 if is_storm else 12.0) * intensity, 2)
    fog_far = round(85.0 - (29.0 if is_storm else 17.0) * intensity, 2)

    # Live chunk shader ambient multiplier (always >= 0.22 so night remains playable)
    amb = float(sky_ambient) * (1.0 - 0.18 * intensity) + lightning * 0.35
    shader_ambient = round(max(0.22, min(1.0, amb)), 4)

    return AtmosphereTint(
        sky_rgb=sky_rgb,
        fog_density=(fog_near, fog_far),
        shader_ambient=shader_ambient,
    )


def build_inventory_panel_rows(
    hud_snap: HudSnapshot,
    craftable_recipes: Sequence[Any] = (),
    *,
    max_craft_options: int = 6,
) -> Tuple[Tuple[InventoryCellView, ...], Tuple[CraftOptionView, ...]]:
    """Project HudSnapshot's 36-slot grid and craftable recipes into UI cell descriptors."""
    cells: List[InventoryCellView] = []
    for slot in hud_snap.inventory_grid:
        if slot.item_id is None or slot.count <= 0:
            label = f"{slot.index + 1}" if slot.index < 9 else ""
        else:
            short_name = slot.display_name[:12]
            label = f"{short_name}\nx{slot.count}" if slot.count > 1 else short_name
        cells.append(
            InventoryCellView(
                slot_index=slot.index,
                item_id=slot.item_id,
                label=label,
                count=slot.count,
                is_hotbar=(slot.index < 9),
                is_selected=(slot.index == hud_snap.selected_slot),
            )
        )

    crafts: List[CraftOptionView] = []
    for rec in list(craftable_recipes)[:max_craft_options]:
        out_id = getattr(rec, "output_item_id", getattr(rec, "recipe_id", ""))
        out_cnt = int(getattr(rec, "output_count", 1))
        name = str(getattr(rec, "display_name", out_id)).replace("_", " ").title()
        crafts.append(
            CraftOptionView(
                recipe_id=str(getattr(rec, "recipe_id", out_id)),
                label=f"Craft {name} x{out_cnt}" if out_cnt > 1 else f"Craft {name}",
                output_item_id=str(out_id),
                output_count=out_cnt,
            )
        )

    return tuple(cells), tuple(crafts)


def build_boss_render_state(boss_manager: Any) -> BossRenderState:
    """Project active BossInstance into 3D transform + HUD Boss HP bar state."""
    boss = getattr(boss_manager, "active_boss", None)
    if boss is None or not getattr(boss, "alive", False):
        return BossRenderState(
            active=False,
            boss_id="",
            display_name="",
            position=(0.0, 0.0, 0.0),
            scale=(1.0, 1.0, 1.0),
            color_rgb=(255, 255, 255),
            hp=0,
            max_hp=0,
            hp_ratio=0.0,
            phase_index=0,
            total_phases=0,
            is_enraged=False,
        )

    view = boss.hud_view()
    scale, base_col, rage_col = _BOSS_VISUAL_STYLES.get(
        view.boss_id,
        ((2.0, 2.0, 2.0), (190, 50, 180), (255, 60, 60)),
    )
    enraged = view.phase_index >= 2
    return BossRenderState(
        active=True,
        boss_id=view.boss_id,
        display_name=view.display_name,
        position=(float(boss.x), float(boss.y), float(boss.z)),
        scale=scale,
        color_rgb=rage_col if enraged else base_col,
        hp=int(view.hp),
        max_hp=int(view.max_hp),
        hp_ratio=float(view.hp_ratio),
        phase_index=int(view.phase_index),
        total_phases=int(view.total_phases),
        is_enraged=enraged,
    )