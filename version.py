"""
Mineria Version & Build Information
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (CORE-006)
"""

VERSION_MAJOR = 0
VERSION_MINOR = 2
VERSION_PATCH = 0
VERSION_TAG = "dev.grafkom"

VERSION = f"{VERSION_MAJOR}.{VERSION_MINOR}.{VERSION_PATCH}-{VERSION_TAG}"
VERSION_TUPLE = (VERSION_MAJOR, VERSION_MINOR, VERSION_PATCH, VERSION_TAG)

CURRENT_MILESTONE = "Milestone A: Academic Final-Project Release"
TARGET_PORTFOLIO_MILESTONE = "Milestone B: Portfolio Game Release"
TARGET_SYSTEM_MILESTONE = "Milestone C: System-Complete Release"

BUILD_DATE = "2026-10-22"
PROJECT_NAME = "Mineria"
PROJECT_DESCRIPTION = "3D Voxel Sandbox and Action-Survival Hybrid (Minecraft Engine + Terraria Entities)"

def get_version_string() -> str:
    return f"{PROJECT_NAME} v{VERSION} ({CURRENT_MILESTONE})"

def get_version_info() -> dict:
    return {
        "project": PROJECT_NAME,
        "version": VERSION,
        "version_tuple": VERSION_TUPLE,
        "milestone": CURRENT_MILESTONE,
        "build_date": BUILD_DATE,
        "description": PROJECT_DESCRIPTION
    }

if __name__ == "__main__":
    print(get_version_string())
