from .contracts import ComplianceFields
from collections import defaultdict
import unicodedata as ud


def index_terms(name: str, synonyms: dict) -> set:
    """公开标题规范化后的词项与同义词一起展开为倒排词项。"""
    terms = set(ud.normalize("NFKC", name).casefold().split())
    expanded = set(terms)
    for term in terms:
        for alias in synonyms.get(term, []):
            normalized = ud.normalize("NFKC", alias).strip().casefold()
            if normalized:
                expanded.add(normalized)
    return expanded


def calculate(request: ComplianceFields) -> dict:
    saleable_lots = request.saleable_lots
    disclosure = request.disclosure
    synonyms = request.synonyms
    postings = defaultdict(set)
    filtered = []
    public = []
    for entry in saleable_lots:
        if entry["scope"] not in disclosure:
            filtered.append(entry["lot"])
            continue
        item = entry["lot"]
        text = ud.normalize("NFKC", entry["name"]).casefold()
        if not text.strip():
            raise ValueError("empty public listing title")
        for term in index_terms(entry["name"], synonyms):
            postings[term].add(item)
        public.append(item)
    return {
        "lot_postings": {k: sorted(v) for k, v in sorted(postings.items())},
        "public_lots": sorted(set(public)),
        "private_lot_count": len(filtered),
    }


def review(request: ComplianceFields, output: dict) -> dict:
    if not (
        set(output["public_lots"])
        == {lot for hits in output["lot_postings"].values() for lot in hits}
    ):
        raise ValueError("compliance_fields" + " 结果无法与业务输入对账")
    result = {
        "published_lot_count": len(output["public_lots"]),
        "removed_private_lots": output["private_lot_count"],
        "auction_dictionary_entries": len(output["lot_postings"]),
    }
    return result
