#!/usr/bin/env python3
"""Memory-conscious anonymous face grouping for authorized local media.
Uses OpenCV YuNet + SFace; it does not identify people or infer names.
Original photos are never moved, edited, or deleted. Default is dry-run.
"""
from __future__ import annotations
import argparse, csv, hashlib, shutil, sys, urllib.request, gc
from pathlib import Path
import cv2
import numpy as np

MODELS = Path.home() / ".cache" / "termux-face-grouper"
MODEL_URLS = {
    "yunet.onnx": "https://github.com/opencv/opencv_zoo/raw/refs/heads/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    "sface.onnx": "https://github.com/opencv/opencv_zoo/raw/refs/heads/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx",
}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}

def get_models():
    MODELS.mkdir(parents=True, exist_ok=True)
    for name, url in MODEL_URLS.items():
        path = MODELS / name
        if not path.exists() or path.stat().st_size < 100_000:
            print(f"Downloading {name} …", flush=True)
            tmp = path.with_suffix(path.suffix + ".part")
            urllib.request.urlretrieve(url, tmp)
            if tmp.stat().st_size < 100_000:
                raise RuntimeError(f"Model download looks incomplete: {name}")
            tmp.replace(path)
    return MODELS / "yunet.onnx", MODELS / "sface.onnx"

def iter_images(roots, excluded):
    # Stream paths; do not build a 6,000+ item list or a duplicate-tracking set.
    for root in roots:
        if not root.exists():
            print(f"Skipping missing folder: {root}")
            continue
        for p in root.rglob("*"):
            if not p.is_file() or p.suffix.lower() not in IMAGE_EXTS:
                continue
            try:
                resolved = p.resolve()
                if any(resolved == ex or ex in resolved.parents for ex in excluded):
                    continue
            except OSError:
                pass
            yield p

def count_images(roots, excluded):
    return sum(1 for _ in iter_images(roots, excluded))

def safe_copy(src: Path, folder: Path):
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / f"{src.parent.name}_{src.name}"
    if dest.exists():
        digest = hashlib.sha1(str(src).encode("utf-8")).hexdigest()[:10]
        dest = folder / f"{src.parent.name}_{src.stem}_{digest}{src.suffix}"
    if not dest.exists():
        shutil.copy2(src, dest)

def main():
    ap = argparse.ArgumentParser(description="Memory-conscious local face grouping")
    ap.add_argument("--source", action="append", help="Folder to scan; may be repeated")
    ap.add_argument("--output", default=str(Path.home() / "storage" / "shared" / "Pictures" / "FaceGroups"))
    ap.add_argument("--threshold", type=float, default=0.43)
    ap.add_argument("--apply", action="store_true", help="Copy photos into review folders")
    ap.add_argument("--report-only", action="store_true", help="Write grouping_report.csv without copying any photos")
    ap.add_argument("--confirm-authorized-media", action="store_true",
                    help="Confirm you have authority and consent to process every selected image")
    ap.add_argument("--no-face", action="store_true", help="Also include photos with no detected face in the CSV/copy output")
    ap.add_argument("--max-dimension", type=int, default=1600, help="Downscale large images for detection; 0 disables")
    args = ap.parse_args()
    if not 0 < args.threshold < 1: ap.error("--threshold must be between 0 and 1")
    if args.max_dimension < 0: ap.error("--max-dimension cannot be negative")
    if args.apply and args.report_only: ap.error("Choose either --apply or --report-only")
    if not args.confirm_authorized_media: ap.error("Pass --confirm-authorized-media only for media you are authorized to process")

    home = Path.home()
    roots = [Path(s).expanduser() for s in args.source] if args.source else [home / "storage/shared/DCIM", home / "storage/shared/Pictures"]
    output = Path(args.output).expanduser()
    roots = [r for r in roots if r.resolve() != output.resolve()]
    excluded = [output.resolve()]

    yunet_path, sface_path = get_models()
    if not hasattr(cv2, "FaceDetectorYN_create") or not hasattr(cv2, "FaceRecognizerSF_create"):
        raise RuntimeError("This OpenCV build lacks YuNet/SFace support.")
    cv2.setNumThreads(1)
    detector = cv2.FaceDetectorYN_create(str(yunet_path), "", (320, 320), 0.85, 0.3, 500)
    recognizer = cv2.FaceRecognizerSF_create(str(sface_path), "")

    total_files = count_images(roots, excluded)
    print(f"Found {total_files} image files. Mode: {'COPY' if args.apply else 'DRY RUN'}", flush=True)
    print("Memory-conscious mode: one image at a time; original photos are never changed.", flush=True)

    # Store only one running centroid and count per group, not every face vector.
    groups = []
    errors = faces_seen = no_face_count = processed = 0
    report_file = None
    writer = None
    if args.apply or args.report_only:
        output.mkdir(parents=True, exist_ok=True)
        report_file = (output / "grouping_report.csv").open("w", newline="", encoding="utf-8")
        writer = csv.writer(report_file)
        writer.writerow(["group", "source_photo"])

    try:
        for idx, path in enumerate(iter_images(roots, excluded), 1):
            processed += 1
            image = None
            try:
                image = cv2.imread(str(path), cv2.IMREAD_COLOR)
                if image is None:
                    errors += 1
                    print(f"[{idx}/{total_files}] Cannot read: {path.name}", flush=True)
                    continue
                h, w = image.shape[:2]
                if args.max_dimension and max(h, w) > args.max_dimension:
                    scale = args.max_dimension / max(h, w)
                    image = cv2.resize(image, (max(1, int(w*scale)), max(1, int(h*scale))), interpolation=cv2.INTER_AREA)
                    h, w = image.shape[:2]
                detector.setInputSize((w, h))
                _, detected = detector.detect(image)
                photo_groups = set()
                if detected is not None:
                    for face in detected:
                        x, y, fw, fh = face[:4]
                        if fw < 25 or fh < 25:
                            continue
                        aligned = recognizer.alignCrop(image, face)
                        feature = recognizer.feature(aligned).reshape(-1).astype(np.float32)
                        norm = float(np.linalg.norm(feature))
                        if norm <= 1e-12: continue
                        feature /= norm
                        best_i, best_score = None, -1.0
                        for gi, group in enumerate(groups):
                            score = float(np.dot(feature, group["centroid"]))
                            if score > best_score:
                                best_i, best_score = gi, score
                        if best_i is not None and best_score >= args.threshold:
                            group = groups[best_i]
                            updated = group["centroid"] * group["count"] + feature
                            updated /= max(float(np.linalg.norm(updated)), 1e-12)
                            group["centroid"] = updated.astype(np.float32)
                            group["count"] += 1
                            photo_groups.add(best_i)
                        else:
                            groups.append({"centroid": feature.copy(), "count": 1})
                            photo_groups.add(len(groups)-1)
                        faces_seen += 1
                if photo_groups:
                    for gi in photo_groups:
                        label = f"Person_{gi+1:03d}"
                        if args.apply:
                            safe_copy(path, output / label)
                        if writer:
                            writer.writerow([label, str(path)])
                elif args.no_face:
                    no_face_count += 1
                    if args.apply:
                        safe_copy(path, output / "No_Face")
                    if writer:
                        writer.writerow(["No_Face", str(path)])
            except Exception as exc:
                errors += 1
                print(f"[{idx}/{total_files}] Processing error ({path.name}): {type(exc).__name__}", flush=True)
            finally:
                if image is not None: del image
            if idx % 25 == 0 or idx == total_files:
                print(f"Processed {idx}/{total_files} | groups: {len(groups)} | faces: {faces_seen} | errors: {errors}", flush=True)
                if report_file: report_file.flush()
                gc.collect()
    finally:
        if report_file: report_file.close()

    if args.apply:
        print(f"Copied review folders to: {output}")
        print(f"CSV report: {output / 'grouping_report.csv'}")
    elif args.report_only:
        print(f"REPORT-ONLY complete; no photos were copied or changed.")
        print(f"CSV report: {output / 'grouping_report.csv'}")
    else:
        print("\nDRY RUN complete; no photos were copied or changed.")
    print(f"Summary: {processed} images processed, {faces_seen} faces, {len(groups)} provisional groups, {errors} errors, {no_face_count} no-face images.")
    print("Grouping is approximate. Review results; original photos were not modified or deleted.")

if __name__ == "__main__":
    try: main()
    except KeyboardInterrupt:
        print("\nStopped by user. Originals remain unchanged.")
        sys.exit(130)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
