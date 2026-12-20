#!/usr/bin/env python3
"""Import an ImageSpider face-grouper CSV as private anonymous CMS candidates.

The CSV is treated as untrusted input. No original media is copied or modified.
"""
import argparse, csv, secrets, sqlite3, sys, time
from pathlib import Path

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("csv_file",type=Path)
    ap.add_argument("--db",type=Path,default=Path.home()/".imagespider"/"imagespider.sqlite3")
    ap.add_argument("--owner-id",type=int,required=True)
    ap.add_argument("--confirm-authorized-media",action="store_true",
                    help="Confirm you are authorized to process the indexed media in this CSV")
    args=ap.parse_args()
    if not args.confirm_authorized_media:
        ap.error("Pass --confirm-authorized-media only if you have authority to process these images")
    if not args.csv_file.is_file() or args.csv_file.stat().st_size>10*1024*1024:
        ap.error("CSV must be a regular file no larger than 10 MB")
    db=sqlite3.connect(str(args.db));db.row_factory=sqlite3.Row
    try:
        user=db.execute("SELECT id,status FROM cms_users WHERE id=?",(args.owner_id,)).fetchone()
        if not user or user["status"]!="active":ap.error("CMS owner account is unavailable")
        media={}
        for row in db.execute("SELECT id,local_path FROM images WHERE local_path IS NOT NULL"):
            if row["local_path"]:
                try: media[str(Path(row["local_path"]).expanduser().resolve())]=row["id"]
                except OSError: pass
        grouped={}
        with args.csv_file.open(newline="",encoding="utf-8-sig") as f:
            reader=csv.DictReader(f)
            if not {"group","source_photo"}.issubset(reader.fieldnames or []):
                ap.error("CSV must contain group and source_photo columns")
            for n,row in enumerate(reader,1):
                if n>100000:ap.error("CSV row limit exceeded")
                group=(row.get("group") or "").strip()
                source=(row.get("source_photo") or "").strip()
                if not group or group.lower()=="no_face" or not source:continue
                try:key=str(Path(source).expanduser().resolve())
                except OSError:continue
                image_id=media.get(key)
                if image_id:grouped.setdefault(group,set()).add(image_id)
        now=int(time.time());created=0;linked=0
        db.execute("BEGIN IMMEDIATE")
        for _,ids in grouped.items():
            if not ids:continue
            code="Candidate-"+secrets.token_hex(6).upper()
            cur=db.execute("INSERT INTO cms_face_candidates(owner_id,candidate_code,status,detector_version,created_at,updated_at) VALUES(?,?,'needs_review','CSV import',?,?)",(args.owner_id,code,now,now))
            for image_id in sorted(ids):
                db.execute("INSERT OR IGNORE INTO cms_face_candidate_media(candidate_id,image_id) VALUES(?,?)",(cur.lastrowid,image_id));linked+=1
            created+=1
        db.commit()
        print(f"Imported {created} anonymous candidate groups and {linked} media references.")
        print("No media files were copied, moved, modified, or deleted.")
    except Exception:
        db.rollback();raise
    finally:db.close()
if __name__=="__main__":
    try:main()
    except KeyboardInterrupt:sys.exit(130)
