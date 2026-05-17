# Photo and Video Sorter

Sorts photos by aspect ratio and videos by extension into folders. Non-destructive: only moves files (no deletion).

## Setup

```bash
pip install -r requirements.txt
```

On systems that use an externally managed Python (e.g. macOS Homebrew), use a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate   # On Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Usage

```bash
python sort_media.py <path>
python sort_media.py <path> --dry-run
python sort_media.py <path> --recursive
```

- **path** – Directory containing photos and videos to sort (required).
- **--dry-run** – Print planned moves without moving any files.
- **--recursive** – Process subdirectories; skips files already inside aspect-ratio or `Videos` folders.

## Resulting layout

Under the given path you get:

- **1-1** – Square photos.
- **4-3** – All 4:3 and 3:4 (landscape and portrait).
- **16-9** – All 16:9 and 9:16 (landscape and portrait).
- **Other** – Photos whose aspect ratio doesn’t match any of the above within tolerance.
- **Videos/** – All videos, with subfolders by extension (e.g. `Videos/mp4`, `Videos/mov`).

## Supported formats

- **Images**: .jpg, .jpeg, .png, .heic, .gif, .webp, .bmp, .tiff  
- **Videos**: .mp4, .mov, .avi, .mkv, .webm, .m4v, .wmv  

If a destination file already exists, the script adds a numeric suffix (e.g. `photo_1.jpg`) to avoid overwriting.

---

## Web app: Listing vs Other

A Flask web app lets you sort photos into **Listing Photos** and **Other** with a swipe UI, then download a zip.

### Run the web app

From the project root (with the same venv as above):

```bash
FLASK_APP=app flask run
```

Then open http://127.0.0.1:5000 in your browser.

Optional: copy `.env.example` to `.env` to set `SECRET_KEY`, `MAX_CONTENT_LENGTH`, `UPLOAD_FOLDER`, and `MAX_PHOTOS_PER_SESSION`. If `.env` is missing, defaults are used (fine for local use).

### Flow

1. **Upload** – Drop or select photos (same image formats as the CLI).
2. **Swipe** – View one photo at a time; swipe or drag left for **Other**, right for **Listing Photos**. Use “Finish later” to stop early.
3. **View & sort Listing Photos** – Open the listing view and drag to reorder. This order is used in the zip and in `listing_photos.txt`.
4. **Download** – Download a zip containing:
   - **Listing Photos/** – Files in your chosen order plus `listing_photos.txt` (comma-separated filenames in that order).
   - **Other/** – Photos you swiped left.
   - **Unclassified/** – Photos not yet swiped (if you used “Finish later”).

Uploads are stored in the system temp directory (or a custom path if `UPLOAD_FOLDER` is set) and are not persisted after you close the browser; the zip is built on demand when you click Download. This makes the app deployable without a fixed disk path.
