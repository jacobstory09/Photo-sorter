"""
Map photo GPS locations and build a numbered thumbnail page.

Usage:
    python3 DJI_data_extract.py
    Pass --photo-dir, --output, and optionally --kml on the command line, or run without
    --no-prompt to enter paths via interactive text prompts (stdin).

Dependencies:
    pip install pillow matplotlib
    # For basemap tiles (Esri imagery + label overlay via contextily; recommended):
    pip install contextily pyproj
"""

from __future__ import annotations

import argparse
import math
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple
import xml.etree.ElementTree as ET

from matplotlib import pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from PIL import Image, ImageFile, ExifTags

try:
    import contextily as cx
except Exception:  # pragma: no cover - optional dependency
    cx = None

try:
    from pyproj import Transformer
except Exception:  # pragma: no cover - optional dependency
    Transformer = None

# Recover even if some images are slightly truncated
ImageFile.LOAD_TRUNCATED_IMAGES = True

# Build a reverse lookup for EXIF tag names
EXIF_TAGS: Dict[str, int] = {v: k for k, v in ExifTags.TAGS.items()}
GPS_TAGS: Dict[int, str] = ExifTags.GPSTAGS


# Build a transformer for Web Mercator (3857) if pyproj is available.
_TRANSFORMER: Optional[Transformer]
if Transformer:
    _TRANSFORMER = Transformer.from_crs("EPSG:4326", "EPSG:3857", always_xy=True)
else:  # pragma: no cover - optional dependency
    _TRANSFORMER = None


@dataclass
class PhotoLocation:
    index: int
    path: Path
    latitude: float
    longitude: float
    height_m: Optional[float] = None
    height_is_relative: bool = True
    flight_yaw_deg: Optional[float] = None


def rational_to_float(value: object) -> float:
    """Convert PIL rational, tuple pair, or number to float."""
    if isinstance(value, (tuple, list)) and len(value) == 2:
        num, den = value
        return float(num) / float(den)
    if hasattr(value, "numerator") and hasattr(value, "denominator"):
        num = getattr(value, "numerator")
        den = getattr(value, "denominator")
        return float(num) / float(den)
    return float(value)


def dms_to_decimal(dms: Sequence[object], ref: str) -> float:
    """Convert GPS degrees/minutes/seconds to decimal degrees."""
    if len(dms) < 3:
        raise ValueError("Invalid DMS tuple")
    degrees = rational_to_float(dms[0])
    minutes = rational_to_float(dms[1])
    seconds = rational_to_float(dms[2])
    value = degrees + (minutes / 60.0) + (seconds / 3600.0)
    if ref.upper().strip() in ("S", "W"):
        return -value
    return value


def lonlat_to_mercator(lon: float, lat: float) -> Tuple[float, float]:
    """Project WGS84 lon/lat to Web Mercator; uses pyproj if available."""
    if _TRANSFORMER:
        x, y = _TRANSFORMER.transform(lon, lat)
        return float(x), float(y)
    # Fallback manual projection
    r_major = 6378137.0
    x = math.radians(lon) * r_major
    y = math.log(math.tan(math.pi / 4.0 + math.radians(lat) / 2.0)) * r_major
    return x, y


def meters_to_feet(val_m: Optional[float]) -> Optional[float]:
    if val_m is None:
        return None
    return val_m * 3.28084


def load_kml_paths(kml_path: Path) -> List[List[Tuple[float, float]]]:
    """Load KML and extract coordinate sequences (LineString/Polygon boundaries)."""
    paths: List[List[Tuple[float, float]]] = []
    try:
        text = kml_path.read_text(errors="ignore")
        root = ET.fromstring(text)
    except Exception as exc:
        print(f"Could not read/parse KML: {kml_path} ({exc})", file=sys.stderr)
        return paths

    for elem in root.iter():
        if elem.tag.lower().endswith("coordinates") and elem.text:
            coords: List[Tuple[float, float]] = []
            for entry in elem.text.strip().split():
                parts = entry.split(",")
                if len(parts) >= 2:
                    try:
                        lon = float(parts[0])
                        lat = float(parts[1])
                        coords.append((lon, lat))
                    except ValueError:
                        continue
            if len(coords) >= 2:
                paths.append(coords)
    return paths


def _find_xmp_chunk(data: bytes) -> Optional[bytes]:
    """Extract the XMP XML chunk from a JPEG file."""
    start = data.find(b"<x:xmpmeta")
    end = data.find(b"</x:xmpmeta>")
    if start == -1 or end == -1:
        return None
    end += len(b"</x:xmpmeta>")
    return data[start:end]


def extract_xmp_fields(path: Path) -> Tuple[Optional[float], Optional[float], bool]:
    """
    Extract height (preferring relative altitude) and FlightYawDegree from XMP metadata.

    Returns (height_m, flight_yaw_deg, is_relative_height).
    """
    try:
        data = path.read_bytes()
    except Exception as exc:  # pragma: no cover - defensive
        print(f"Could not read file for XMP: {path.name}: {exc}", file=sys.stderr)
        return None, None, False

    xmp_bytes = _find_xmp_chunk(data)
    if not xmp_bytes:
        return None, None, False

    try:
        root = ET.fromstring(xmp_bytes)
    except Exception as exc:  # pragma: no cover - defensive
        print(f"Could not parse XMP XML in {path.name}: {exc}", file=sys.stderr)
        return None, None, False

    def find_numeric(tag_names: Sequence[str]) -> Optional[float]:
        def parse_value(val: object) -> Optional[float]:
            if isinstance(val, (int, float)):
                return float(val)
            try:
                # Extract first numeric token (handles strings with units)
                match = re.search(r"[-+]?[0-9]*\.?[0-9]+", str(val))
                if match:
                    return float(match.group())
            except Exception:
                return None
            return None

        for elem in root.iter():
            # Check attributes first (DJI often stores values on attributes)
            for attr_key, attr_val in elem.attrib.items():
                local = attr_key.split("}")[-1]
                if local in tag_names:
                    parsed = parse_value(attr_val)
                    if parsed is not None:
                        return parsed

            # Then check element text
            local = elem.tag.split("}")[-1]
            if local in tag_names and elem.text:
                parsed = parse_value(elem.text)
                if parsed is not None:
                    return parsed
        return None

    rel_height = find_numeric(["drone-dji:RelativeAltitude", "RelativeAltitude"])
    abs_height = find_numeric(["drone-dji:AbsoluteAltitude", "AbsoluteAltitude"])
    height = rel_height if rel_height is not None else abs_height
    is_relative = rel_height is not None
    yaw = find_numeric(["FlightYawDegree", "drone-dji:FlightYawDegree"])
    return height, yaw, is_relative


def extract_gps(path: Path) -> Optional[Tuple[float, float]]:
    """Return (lat, lon) if GPS EXIF exists, else None."""
    try:
        with Image.open(path) as img:
            exif_data = img._getexif() or {}
    except Exception as exc:  # pragma: no cover - defensive
        print(f"Could not read EXIF from {path.name}: {exc}", file=sys.stderr)
        return None

    gps_info = exif_data.get(EXIF_TAGS.get("GPSInfo", 34853))
    if not gps_info:
        return None

    gps_named: Dict[str, object] = {GPS_TAGS.get(k, k): v for k, v in gps_info.items()}
    lat = gps_named.get("GPSLatitude")
    lat_ref = gps_named.get("GPSLatitudeRef")
    lon = gps_named.get("GPSLongitude")
    lon_ref = gps_named.get("GPSLongitudeRef")
    if not all([lat, lat_ref, lon, lon_ref]):
        return None

    try:
        latitude = dms_to_decimal(lat, str(lat_ref))  # type: ignore[arg-type]
        longitude = dms_to_decimal(lon, str(lon_ref))  # type: ignore[arg-type]
    except Exception as exc:  # pragma: no cover - defensive
        print(f"Could not parse GPS for {path.name}: {exc}", file=sys.stderr)
        return None
    return latitude, longitude


def apply_orientation(img: Image.Image) -> Image.Image:
    """Rotate the image according to its EXIF orientation."""
    try:
        exif = img._getexif() or {}
    except Exception:
        return img

    orientation_key = EXIF_TAGS.get("Orientation", 274)
    orientation = exif.get(orientation_key)
    if orientation == 3:
        return img.rotate(180, expand=True)
    if orientation == 6:
        return img.rotate(270, expand=True)
    if orientation == 8:
        return img.rotate(90, expand=True)
    return img


def find_photos(photo_dir: Path, max_images: Optional[int] = None) -> List[Path]:
    """Return a sorted list of image paths."""
    extensions = {".jpg", ".jpeg", ".png", ".heic", ".tif", ".tiff"}
    photos: List[Path] = []
    for path in sorted(photo_dir.iterdir()):
        if max_images and len(photos) >= max_images:
            break
        if path.is_file() and path.suffix.lower() in extensions:
            photos.append(path)
    return photos


def collect_locations(photo_dir: Path, max_images: Optional[int] = None) -> List[PhotoLocation]:
    """Gather photos that have GPS data."""
    photos = find_photos(photo_dir, max_images)
    locations: List[PhotoLocation] = []
    missing_gps: List[Path] = []

    for idx, photo in enumerate(photos, start=1):
        coords = extract_gps(photo)
        if coords:
            lat, lon = coords
            # idx is position in sorted directory listing (includes files without GPS).
            height, yaw, is_relative = extract_xmp_fields(photo)
            locations.append(
                PhotoLocation(
                    index=idx,
                    path=photo,
                    latitude=lat,
                    longitude=lon,
                    height_m=height,
                    height_is_relative=is_relative,
                    flight_yaw_deg=yaw,
                )
            )
        else:
            missing_gps.append(photo)

    if missing_gps:
        print(f"Skipped {len(missing_gps)} photo(s) without GPS:", file=sys.stderr)
        for p in missing_gps[:5]:
            print(f"  - {p.name}", file=sys.stderr)
        if len(missing_gps) > 5:
            print("  ...", file=sys.stderr)
    return locations


def pad_range(values: Iterable[float], pad_ratio: float = 0.05) -> Tuple[float, float]:
    values = list(values)
    if not values:
        return 0.0, 1.0
    min_v, max_v = min(values), max(values)
    span = max(max_v - min_v, 1e-6)
    pad = span * pad_ratio
    return min_v - pad, max_v + pad


def plot_map(
    locations: List[PhotoLocation],
    pdf: PdfPages,
    kml_paths: Optional[List[List[Tuple[float, float]]]] = None,
) -> None:
    """Plot points over a hybrid (imagery + labels) basemap when available."""
    if not locations:
        return
    # Use US letter proportions so the map fills an 8.5x11" page.
    fig, ax = plt.subplots(figsize=(8.5, 11))

    lats = [p.latitude for p in locations]
    lons = [p.longitude for p in locations]

    xs: List[float] = []
    ys: List[float] = []
    for lon, lat in zip(lons, lats):
        x, y = lonlat_to_mercator(lon, lat)
        xs.append(x)
        ys.append(y)
    overlay_lines_x: List[List[float]] = []
    overlay_lines_y: List[List[float]] = []
    if kml_paths:
        for path in kml_paths:
            line_x: List[float] = []
            line_y: List[float] = []
            for lon, lat in path:
                x, y = lonlat_to_mercator(lon, lat)
                line_x.append(x)
                line_y.append(y)
            if len(line_x) >= 2:
                overlay_lines_x.append(line_x)
                overlay_lines_y.append(line_y)

    # Determine arrow length based on map span
    span_x = max(xs) - min(xs) if xs else 1.0
    span_y = max(ys) - min(ys) if ys else 1.0
    base_span = max(span_x, span_y, 1.0)
    arrow_len = base_span * 0.04

    arrow_endpoints_x: List[float] = []
    arrow_endpoints_y: List[float] = []

    if overlay_lines_x:
        for lx, ly in zip(overlay_lines_x, overlay_lines_y):
            ax.plot(lx, ly, color="#ffd60a", linewidth=2, alpha=0.8, zorder=2)

    ax.scatter(xs, ys, marker="o", color="#1f77b4", zorder=4)

    for loc, x, y in zip(locations, xs, ys):
        ax.text(
            x,
            y,
            str(loc.index),
            fontsize=9,
            ha="center",
            va="center",
            weight="bold",
            color="black",
            zorder=5,
        )

        if loc.flight_yaw_deg is not None:
            heading_rad = math.radians(loc.flight_yaw_deg)
            dx = math.sin(heading_rad) * arrow_len
            dy = math.cos(heading_rad) * arrow_len
            ax.annotate(
                "",
                xy=(x + dx, y + dy),
                xytext=(x, y),
                arrowprops=dict(arrowstyle="->", color="#d62728", lw=1.5),
                zorder=6,
            )
            arrow_endpoints_x.append(x + dx)
            arrow_endpoints_y.append(y + dy)

    extent_xs = xs + arrow_endpoints_x
    extent_ys = ys + arrow_endpoints_y
    for lx, ly in zip(overlay_lines_x, overlay_lines_y):
        extent_xs.extend(lx)
        extent_ys.extend(ly)

    ax.set_title("Photo GPS Locations (Hybrid basemap)")
    ax.set_xticks([])
    ax.set_yticks([])

    # Pad extent in Web Mercator units
    x_min, x_max = pad_range(extent_xs if extent_xs else xs)
    y_min, y_max = pad_range(extent_ys if extent_ys else ys)
    ax.set_xlim(x_min, x_max)
    ax.set_ylim(y_min, y_max)

    basemap_added = False
    if cx:
        try:
            # Hybrid feel: imagery + label overlay
            cx.add_basemap(ax, source=cx.providers.Esri.WorldImagery, alpha=1.0)
            cx.add_basemap(ax, source=cx.providers.Stamen.TerrainLabels, alpha=0.6)
            basemap_added = True
        except Exception as exc:  # pragma: no cover - network / tile issues
            print(f"Could not fetch basemap tiles (Esri imagery / label overlay): {exc}", file=sys.stderr)

    if not basemap_added:
        ax.grid(True, linestyle="--", linewidth=0.5, alpha=0.6, zorder=1)
        ax.set_xlabel("Longitude (approx)")
        ax.set_ylabel("Latitude (approx)")

    fig.subplots_adjust(left=0.05, right=0.95, top=0.95, bottom=0.05)
    note_lines = []
    if any(loc.height_is_relative and loc.height_m is not None for loc in locations):
        note_lines.append("Relative heights are vs. takeoff point.")
    if any(not loc.height_is_relative and loc.height_m is not None for loc in locations):
        note_lines.append("Some heights are absolute (MSL) because relative altitude was not present.")
    if note_lines:
        ax.text(
            0.5,
            0.02,
            " ".join(note_lines),
            transform=fig.transFigure,
            ha="center",
            va="bottom",
            fontsize=8,
            color="red",
        )
    pdf.savefig(fig, bbox_inches="tight")
    plt.close(fig)


def format_val(val: Optional[float], suffix: str = "") -> str:
    if val is None:
        return "—"
    return f"{val:.2f}{suffix}"


def plot_thumbnails(locations: List[PhotoLocation], pdf: PdfPages, cols: int = 4) -> None:
    if not locations:
        return
    rows = math.ceil(len(locations) / cols)
    fig, axes = plt.subplots(rows, cols, figsize=(cols * 3, rows * 3))
    axes_list = axes.ravel() if hasattr(axes, "ravel") else [axes]

    for ax in axes_list:
        ax.axis("off")

    for loc, ax in zip(locations, axes_list):
        try:
            with Image.open(loc.path) as img:
                img = apply_orientation(img)
                img.thumbnail((600, 600))
                ax.imshow(img)
        except Exception as exc:  # pragma: no cover - defensive
            ax.text(0.5, 0.5, f"Could not load\n{loc.path.name}\n{exc}", ha="center", va="center")
        height_ft = meters_to_feet(loc.height_m)
        if loc.height_m is None:
            height_text = "—"
        else:
            height_text = format_val(height_ft, " ft")
            if not loc.height_is_relative:
                height_text += " (MSL fallback)"
        ax.set_title(f"{loc.index}: {loc.path.name}\nHeight: {height_text}", fontsize=8)

    fig.suptitle("Photo Thumbnails", fontsize=12)
    pdf.savefig(fig, bbox_inches="tight")
    plt.close(fig)

def build_pdf(locations: List[PhotoLocation], output: Path, kml_paths: Optional[List[List[Tuple[float, float]]]] = None) -> None:
    with PdfPages(output) as pdf:
        plot_map(locations, pdf, kml_paths=kml_paths)
        plot_thumbnails(locations, pdf)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Plot photo GPS points and build a PDF (map + thumbnails). "
        "Use flags below or run without --no-prompt for interactive text prompts."
    )
    parser.add_argument(
        "--photo-dir",
        type=Path,
        default=Path("."),
        help="Directory containing photos (non-recursive; default: current directory).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("photo_map.pdf"),
        help="Output PDF path (map + thumbnails).",
    )
    parser.add_argument(
        "--max-images",
        type=int,
        default=None,
        help="Optional cap on number of photos to process (useful for quick tests).",
    )
    parser.add_argument(
        "--kml",
        type=Path,
        default=None,
        help="Optional KML overlay to draw on the map.",
    )
    parser.add_argument(
        "--no-prompt",
        action="store_true",
        help="Skip interactive prompts (use provided arguments as-is).",
    )
    return parser.parse_args()


def _prompt_cli_paths(default_photo_dir: Path, default_output: Path, default_kml: Optional[Path]) -> Tuple[Path, Path, Optional[Path]]:
    """Text-based prompt fallback."""
    def clean_path(val: str) -> Optional[Path]:
        v = val.strip()
        if not v:
            return None
        if (v.startswith("'") and v.endswith("'")) or (v.startswith('"') and v.endswith('"')):
            v = v[1:-1]
        return Path(v)

    print("\nPhoto/Output Selection")
    print("-" * 24)
    photo_in = input(f"Photo folder [{default_photo_dir}]: ").strip()
    output_in = input(f"Output file or directory [{default_output}]: ").strip()
    kml_in = input(f"Optional KML overlay [{default_kml if default_kml else 'none'}]: ").strip()

    photo_dir = clean_path(photo_in) or default_photo_dir
    output_path = clean_path(output_in) or default_output
    kml_path = clean_path(kml_in) or default_kml
    return photo_dir, output_path, kml_path


def prompt_for_paths(default_photo_dir: Path, default_output: Path, default_kml: Optional[Path]) -> Tuple[Path, Path, Optional[Path]]:
    """Ask for photo folder, output location, and optional KML via interactive text prompts."""
    return _prompt_cli_paths(default_photo_dir, default_output, default_kml)


def main() -> None:
    args = parse_args()
    photo_dir = args.photo_dir
    output_arg = args.output
    kml_arg = args.kml
    if not args.no_prompt:
        photo_dir, output_arg, kml_arg = prompt_for_paths(photo_dir, output_arg, kml_arg)
    if not photo_dir.is_dir():
        print(f"Photo directory not found: {photo_dir}", file=sys.stderr)
        sys.exit(1)

    locations = collect_locations(photo_dir, max_images=args.max_images)
    if not locations:
        print("No photos with GPS data found.", file=sys.stderr)
        sys.exit(1)

    # Resolve output: accept a directory or a filename (default to .pdf)
    output_path: Path
    if output_arg.exists() and output_arg.is_dir():
        output_path = output_arg / "photo_map.pdf"
    else:
        output_path = output_arg
        # Heuristic: if suffix is missing, treat as directory unless user typed a .pdf
        if output_path.suffix.lower() != ".pdf":
            if "." not in output_path.name:
                output_path = output_path / "photo_map.pdf"
            else:
                output_path = output_path.with_suffix(".pdf")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    kml_paths: Optional[List[List[Tuple[float, float]]]] = None
    if kml_arg:
        if not kml_arg.exists():
            print(f"KML not found: {kml_arg}", file=sys.stderr)
        else:
            kml_paths = load_kml_paths(kml_arg)
            print(f"Loaded {len(kml_paths)} KML path(s) from {kml_arg}")

    print("XMP metadata (Height, FlightYawDegree):")
    for loc in locations:
        height_ft = meters_to_feet(loc.height_m)
        height = format_val(height_ft, " ft")
        yaw = format_val(loc.flight_yaw_deg, "°")
        height_label = "relative" if loc.height_is_relative and loc.height_m is not None else "absolute"
        if loc.height_m is None:
            height_label = "missing"
        print(f"{loc.index}: {loc.path.name} -> height {height} ({height_label}), yaw {yaw}")

    build_pdf(locations, output_path, kml_paths=kml_paths)
    print(f"Wrote {output_path} with {len(locations)} geotagged photos.")


if __name__ == "__main__":
    main()
