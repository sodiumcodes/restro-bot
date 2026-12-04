"""Multi-cafe menu ingestion CLI with per-file transactions, diet inference, and --dry-run."""
import argparse
from pathlib import Path
from sqlalchemy import select
from app.database.connection import SessionLocal
from app.database.models import Cafe, MenuItem
from app.llm.llm_router import get_llm
from app.services.diet_inference import infer_diet_batch
from app.services.embedding_sync import count_items_needing_embedding
from app.services.menu_ingestion import parse_cafe_workbook

DATA_DIR = Path(__file__).resolve().parents[2] / "data"


def _upsert_cafe(db, cafe_data: dict) -> None:
    cafe = db.get(Cafe, cafe_data["cafe_id"])
    if cafe is None:
        db.add(Cafe(**cafe_data))
    else:
        for k, v in cafe_data.items():
            setattr(cafe, k, v)


def ingest_file(path: Path, db, llm=None, dry_run: bool = False) -> dict:
    """Validate and ingest one cafe workbook in a single transaction."""
    cafe_data, parsed_items, warnings = parse_cafe_workbook(path)
    for w in warnings:
        print(f"WARNING: {w}")

    stats = {"cafe_id": cafe_data["cafe_id"], "cafe_name": cafe_data["name"], "total": len(parsed_items),
             "inserted": 0, "updated": 0, "unchanged": 0, "unavailable": 0, "warnings": len(warnings)}
    if dry_run:
        return stats

    _upsert_cafe(db, cafe_data)
    existing = {
        m.name: m
        for m in db.scalars(select(MenuItem).where(MenuItem.cafe_id == cafe_data["cafe_id"], MenuItem.deleted_at.is_(None))).all()
    }
    seen_names = {it["name"] for it in parsed_items}

    # Re-run diet inference only for new items or items whose semantic text changed.
    need_diet = [it for it in parsed_items if it["name"] not in existing or existing[it["name"]].content_hash != it["content_hash"]]
    diet_results = infer_diet_batch(need_diet, llm) if need_diet else []
    diet_by_name = {it["name"]: res for it, res in zip(need_diet, diet_results)}

    for raw in parsed_items:
        has_alg_warn = bool(raw.pop("allergen_warnings", []))
        item = existing.get(raw["name"])
        if item is None:
            label, reason = diet_by_name.get(raw["name"], ("unclear", "Not specified"))
            db.add(MenuItem(**raw, diet_label=label, diet_reason=reason, inferred_fields=["diet_label"], needs_review=True))
            stats["inserted"] += 1
            continue

        semantic_changed = item.content_hash != raw["content_hash"]
        changed = any(getattr(item, k) != v for k, v in raw.items())
        if semantic_changed:
            label, reason = diet_by_name.get(raw["name"], ("unclear", "Not specified"))
            item.diet_label, item.diet_reason = label, reason
            item.inferred_fields = sorted(set(item.inferred_fields or []) | {"diet_label"})
            item.needs_review = True
            changed = True
        if has_alg_warn and not item.needs_review:
            item.needs_review = True
            changed = True
        for k, v in raw.items():
            setattr(item, k, v)
        stats["updated" if changed else "unchanged"] += 1

    # Mark items absent from the latest sheet unavailable instead of deleting them.
    for name, item in existing.items():
        if name not in seen_names and item.is_available:
            item.is_available = False
            stats["unavailable"] += 1

    db.commit()
    stats["needs_embedding"] = count_items_needing_embedding(db, cafe_data["cafe_id"])
    return stats


def ingest_directory(data_dir: Path = DATA_DIR, dry_run: bool = False, use_llm: bool = True) -> list[dict]:
    """Ingest all .xlsx files in data_dir, isolating failures per file."""
    files = [p for p in sorted(data_dir.glob("*.xlsx")) if not p.name.startswith("~$")]
    llm = None
    if not dry_run and use_llm:
        try:
            llm = get_llm(temperature=0.0)
        except Exception as exc:
            print(f"WARNING: LLM unavailable ({exc}); diet labels will default to unclear.")

    summaries: list[dict] = []
    for path in files:
        with SessionLocal() as db:
            try:
                stats = ingest_file(path, db, llm=llm, dry_run=dry_run)
                summaries.append(stats)
            except Exception as exc:
                db.rollback()
                print(f"ERROR rejecting {path.name}:\n{exc}")
                summaries.append({"cafe_id": path.stem, "error": str(exc)})
    for s in summaries:
        print("Summary:", s)
    if any(s.get("needs_embedding") for s in summaries):
        print("Some dishes need embeddings. Run: python -m scripts.generate_embeddings")
    return summaries


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Ingest multi-cafe menu Excel files.")
    parser.add_argument("--dry-run", action="store_true", help="Validate files without writing to the database.")
    args = parser.parse_args()
    ingest_directory(dry_run=args.dry_run)
