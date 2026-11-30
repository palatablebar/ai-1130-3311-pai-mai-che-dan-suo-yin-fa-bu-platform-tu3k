from .contracts import AuctionIngress


def calculate(request: AuctionIngress) -> dict:
    catalog_events = request.catalog_events
    frozen_at = request.frozen_at
    accepted, delayed = [], []
    for event in catalog_events:
        if event["edition"] < 1 or event["state"] not in {"live", "withdrawn"} or not event["lot"]:
            raise ValueError("malformed sale bulletin")
        if max(event["received"], event["valid"]) > frozen_at:
            delayed.append(event["lot"])
        else:
            accepted.append(event)
    return {
        "visible_lot_events": sorted(
            accepted, key=lambda row: (row["lot"], row["edition"], row["received"])
        ),
        "deferred_lots": sorted(set(delayed)),
    }


def review(request: AuctionIngress, output: dict) -> dict:
    if not (
        all(
            max(row["received"], row["valid"]) <= request.frozen_at
            for row in output["visible_lot_events"]
        )
    ):
        raise ValueError("auction_ingress" + " 结果无法与业务输入对账")
    result = {
        "accepted_lot_bulletins": len(output["visible_lot_events"]),
        "deferred_lot_identities": len(output["deferred_lots"]),
        "latest_visible_revision": max(
            (row["edition"] for row in output["visible_lot_events"]), default=None
        ),
    }
    by_edition_type = {}
    for notice in output["visible_lot_events"]:
        edition = str(notice["edition"])
        history = by_edition_type.setdefault(edition, [])
        history.append(notice["lot"])
    result["announced_lots_per_revision"] = {
        version: sorted(set(lots)) for version, lots in by_edition_type.items()
    }
    return result
