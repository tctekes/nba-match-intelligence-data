"""Whole-game fallback for delayed releases and unavailable ESPN summaries."""
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path

import independent_core_fields as independent
import multi_source_recovery as recovery
import nba_baseline_v01 as model


def parser():
    # Share the strict NBA final-report reader; never invoke the research pipeline.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "research"))
    try:
        import espn_first_continuity
        return espn_first_continuity
    finally:
        sys.path.remove(str(Path(__file__).resolve().parents[2] / "research"))


def event_for(documents, key, game_id):
    day, teams = key
    event, = [e for e in documents[day]["events"] if str(e["id"]) == game_id]
    entries = event["competitions"][0]["competitors"]
    sides = {x["homeAway"]: model.norm(x["team"]["abbreviation"]) for x in entries}
    if (not event["status"]["type"]["completed"] or len(entries) != 2
            or set(sides) != {"home", "away"} or tuple(sorted(sides.values())) != teams):
        raise ValueError("Final identity mismatch " + game_id)
    return dict(day=day, id=game_id, **sides,
                scores={sides[x["homeAway"]]: int(x["score"]) for x in entries},
                names={sides[x["homeAway"]]: x["team"]["displayName"] for x in entries})


def summary(game_id):
    url = independent.ESPN_SUMMARY + "?event=" + game_id
    try:
        raw = independent.shared.get_bytes(url)
        doc = json.loads(raw)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None
    entries = (doc.get("boxscore") or {}).get("teams") or []
    if not entries:
        return None
    if len(entries) == 1:
        return None
    if len(entries) != 2:
        raise ValueError("Incomplete ESPN identity " + game_id)
    fields = {}
    for item in entries:
        team = model.norm(item["team"]["abbreviation"])
        if team in fields:
            raise ValueError("ESPN ambiguous identity " + game_id)
        if not item.get("statistics"):
            return None
        fields[team] = independent.espn_team_fields(item)
    return fields, {"url": url, "sha256": hashlib.sha256(raw).hexdigest()}


def report(event, log):
    data, turnovers, receipt = parser().pdf_fields(event)
    log.append(dict(receipt, espn_game_id=event["id"], turnovers=turnovers,
                    observed_utc=dt.datetime.now(dt.timezone.utc).isoformat()))
    return data


def release(url, type_name, hashes, label):
    try:
        rows, digest = recovery.source_csv(url)
    except OSError:
        return {}
    hashes[label] = digest
    return recovery.source_index(rows, "game_id", "season", "2027", type_name, "2")


def restore(bsl, ids, documents):
    if set(bsl) - set(ids):
        raise ValueError("Unexplained BSL-only game")
    missing = sorted(set(ids) - set(bsl))
    reports, receipts, hashes = [], [], {}
    info = dict(recovered=len(missing), fallback_games=receipts, nba_reports=reports,
                source="Whole-game recovery by game ID", release_shas=hashes,
                fallback_source_shas={})
    if not missing:
        return {}, {}, info
    reader = parser()
    espn = release(recovery.ESPN_RELEASE, "season_type", hashes, "espn_release_sha256")
    nba = release(recovery.NBA_RELEASE, "season_type_id", hashes, "nba_stats_release_sha256")
    lookup = recovery.official_index(nba)
    groups, conflicts = {}, {}
    for key in missing:
        gid = ids[key]
        event = event_for(documents, key, gid)
        rec = dict(date=key[0], teams=list(key[1]), espn_game_id=gid)
        receipts.append(rec)
        live = summary(gid)
        if live:
            rec["summary"] = live[1]
        if gid in espn:
            fields, _ = reader.espn_release_pair(espn[gid], event)
            rec["primary"] = "espn_release"
        elif live:
            fields = live[0]
            rec["primary"] = "espn_summary"
        else:
            raise ValueError("No independent non-NBA box for " + gid)
        pair = reader.make_pair(event["day"], fields, event["scores"])
        mismatch = {}
        if live:
            if set(fields) != set(live[0]):
                raise ValueError("Summary identity mismatch " + gid)
            delta = reader.diff(fields, live[0])
            if delta:
                mismatch["espn_summary"] = delta
        lookup_key = (tuple(sorted(event["scores"].items())), event["home"])
        if gid in espn and lookup.get(lookup_key):
            found, _, audit = recovery.one_fallback(gid, espn[gid], lookup)
            if found != key:
                raise ValueError("Release game identity mismatch")
            rec["nba_stats_game_id"] = audit["nba_stats_game_id"]
            if audit["mismatches"]:
                mismatch["nba_stats"] = audit["mismatches"]
        if not live or "nba_stats_game_id" not in rec:
            official = report(event, reports)
            rec["nba_pdf_sha256"] = reports[-1]["sha256"]
            delta = reader.diff(fields, official)
            if delta:
                mismatch["nba_pdf"] = delta
        groups[key] = pair
        if mismatch:
            conflicts[key] = dict(rec, mismatches=mismatch)
        print("Box recovery", gid, rec["primary"], "NBA PDF" if "nba_pdf_sha256" in rec
              else "NBA Stats", "QUARANTINE" if mismatch else "PASS", flush=True)
    # Separate family manifests for mixed deliveries. Raw digests stay in receipts.
    for family, labels in (("espn", ("primary", "summary")),
                           ("nba", ("nba_stats_game_id", "nba_pdf_sha256"))):
        manifest = [{k: row[k] for k in ("espn_game_id", *labels) if k in row}
                    for row in receipts]
        manifest.append({k: v for k, v in hashes.items() if k.startswith(family)})
        raw = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
        info["fallback_source_shas"][family+"_manifest_sha256"] = hashlib.sha256(raw).hexdigest()
    return groups, conflicts, info
