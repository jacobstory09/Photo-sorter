#!/usr/bin/env python3
"""
Sort photos by aspect ratio and videos by extension.
Non-destructive: moves files into organized folders.
"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

try:
    from PIL import Image
except ImportError:
    print("Error: Pillow is required. Run: pip install -r requirements.txt", file=sys.stderr)
    sys.exit(1)

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:
    pass  # HEIC optional; .heic files will be skipped if pillow-heif not installed


# One folder per aspect ratio; landscape and portrait are separate (no normalizing).
# Ratio = width/height (so 4:3 = 4/3, 3:4 = 3/4).
CANONICAL_RATIOS = [
    ("1-1", 1.0),
    ("4-3", 4 / 3),
    ("3-4", 3 / 4),
    ("16-9", 16 / 9),
    ("9-16", 9 / 16),
    ("3-2", 3 / 2),
    ("2-3", 2 / 3),
    ("5-4", 5 / 4),
    ("4-5", 4 / 5),
    ("21-9", 21 / 9),
    ("9-21", 9 / 21),
    ("2-1", 2.0),
    ("1-2", 0.5),
]
TOLERANCE = 0.15  # 15% deviation → "Other"

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".heic", ".gif", ".webp", ".bmp", ".tiff"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v", ".wmv"}
ASPECT_FOLDER_NAMES = {r[0] for r in CANONICAL_RATIOS}
VIDEOS_FOLDER = "Videos"


def get_aspect_ratio_label(width: int, height: int) -> str:
    """Return folder name for the nearest aspect ratio, or 'Other'.
    Uses actual width/height (no rotation); landscape and portrait are separate.
    """
    if width <= 0 or height <= 0:
        return "Other"
    actual = width / height
    best_label = "Other"
    best_diff = float("inf")
    for label, canonical in CANONICAL_RATIOS:
        diff = abs(actual - canonical) / canonical
        if diff < best_diff:
            best_diff = diff
            best_label = label
    return best_label if best_diff <= TOLERANCE else "Other"


def get_image_size(path: Path) -> tuple[int, int] | None:
    """Return (width, height) as stored in the file (raw dimensions, no EXIF rotation).
    Aspect ratio is based on actual pixel layout only.
    """
    try:
        with Image.open(path) as img:
            return img.size
    except Exception:
        return None


def unique_dest(dest_dir: Path, filename: str) -> Path:
    """If dest_dir/filename exists, return path with numeric suffix to avoid overwrite."""
    dest = dest_dir / filename
    if not dest.exists():
        return dest
    stem = dest.stem
    suffix = dest.suffix
    n = 1
    while True:
        candidate = dest_dir / f"{stem}_{n}{suffix}"
        if not candidate.exists():
            return candidate
        n += 1


def collect_files(root: Path, recursive: bool) -> list[Path]:
    """Return list of file paths to process (flat or recursive)."""
    if not recursive:
        return [p for p in root.iterdir() if p.is_file()]
    files = []
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        # Skip files inside our own output folders
        rel = p.relative_to(root)
        parts = rel.parts
        if len(parts) > 1:
            if parts[0] == VIDEOS_FOLDER or parts[0] in ASPECT_FOLDER_NAMES or parts[0] == "Other":
                continue
        files.append(p)
    return files


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Sort photos by aspect ratio and videos by extension into folders."
    )
    parser.add_argument(
        "path",
        type=Path,
        help="Directory containing photos and videos to sort",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print what would be done without moving files",
    )
    parser.add_argument(
        "--recursive",
        action="store_true",
        help="Process subdirectories (skip already-created aspect/Videos folders)",
    )
    parser.add_argument(
        "--batch-guide",
        action="store_true",
        help="After sorting, write a text file listing each image folder path and file count (for use when adding sources in Affinity Photo Batch Job)",
    )
    parser.add_argument(
        "--open-finder",
        action="store_true",
        help="(macOS) Open the sorted folder in Finder after a successful run",
    )
    args = parser.parse_args()
    root = args.path.resolve()

    if not root.is_dir():
        print(f"Error: not a directory: {root}", file=sys.stderr)
        sys.exit(1)

    files = collect_files(root, args.recursive)
    moved = 0
    skipped = 0
    errors = 0
    image_folder_counts: dict[str, int] = {}  # folder name -> number of images moved in

    for filepath in files:
        suffix = filepath.suffix.lower()
        if suffix in VIDEO_EXTENSIONS:
            ext_folder = suffix.lstrip(".")
            dest_dir = root / VIDEOS_FOLDER / ext_folder
            dest_path = unique_dest(dest_dir, filepath.name)
            if args.dry_run:
                print(f"Would move: {filepath} -> {dest_path}")
            else:
                try:
                    dest_dir.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(filepath), str(dest_path))
                    moved += 1
                except OSError as e:
                    print(f"Error moving {filepath}: {e}", file=sys.stderr)
                    errors += 1
            continue

        if suffix not in IMAGE_EXTENSIONS:
            skipped += 1
            continue

        size = get_image_size(filepath)
        if size is None:
            print(f"Skip (unreadable): {filepath}", file=sys.stderr)
            errors += 1
            continue

        width, height = size
        label = get_aspect_ratio_label(width, height)
        dest_dir = root / label
        dest_path = unique_dest(dest_dir, filepath.name)
        if args.dry_run:
            print(f"Would move: {filepath} -> {dest_path}  [{label}]")
        else:
            try:
                dest_dir.mkdir(parents=True, exist_ok=True)
                shutil.move(str(filepath), str(dest_path))
                moved += 1
                image_folder_counts[label] = image_folder_counts.get(label, 0) + 1
            except OSError as e:
                print(f"Error moving {filepath}: {e}", file=sys.stderr)
                errors += 1

    if not args.dry_run:
        print(f"Moved: {moved}, skipped (unknown type): {skipped}, errors: {errors}")

        if args.batch_guide and image_folder_counts:
            guide_path = root / "Affinity_batch_folders.txt"
            with open(guide_path, "w") as f:
                f.write("Image folders created by sort_media.py — use these in File > New Batch Job > Add\n\n")
                for name in sorted(image_folder_counts):
                    count = image_folder_counts[name]
                    f.write(f"{root / name}\t({count} file{'s' if count != 1 else ''})\n")
            print(f"Wrote folder list: {guide_path}")

        if args.open_finder and moved > 0:
            try:
                subprocess.run(["open", str(root)], check=True)
            except (subprocess.CalledProcessError, FileNotFoundError):
                pass


if __name__ == "__main__":
    main()
