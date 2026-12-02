#!/usr/bin/env python3
"""Publish only a separately namespaced SHADOW aggregate after strict receipt checks."""
import argparse,datetime as dt,hashlib,json,math,os
from pathlib import Path
from zoneinfo import ZoneInfo
ROOT=Path(__file__).resolve().parents[1]
def sha(raw):return hashlib.sha256(raw).hexdigest()
def require(condition,message):
    if not condition:raise ValueError(message)
def publish(report_path):
    raw=report_path.read_bytes();r=json.loads(raw)
    today=dt.datetime.now(dt.timezone.utc).astimezone(ZoneInfo("America/New_York")).date()
    require(r["status"]=="SHADOW_PASS_NOT_PRODUCTION","SHADOW gate failed")
    require(r["through"]==(today-dt.timedelta(days=1)).isoformat(),"not latest closed NBA date")
    require(r["baseline_snapshot_parity"]["pass"],"old input parity")
    teams=set("ATL BKN BOS CHA CHI CLE DAL DEN DET GSW HOU IND LAC LAL MEM MIA MIL MIN NOP NYK OKC ORL PHI PHX POR SAC SAS TOR UTA WAS".split())
    require(set(r["teams"])==teams,"30-team gate")
    require(r["raw"]==r["accepted"]+r["excluded"] and r["excluded"]<=min(12,max(1,int(r["raw"]*.02))),"whole-game count gate")
    require(sum(x["n"] for x in r["teams"].values())==2*r["accepted"]==r["gp"],"GP gate")
    for t,v in r["teams"].items():
        require(v["n"]>0 and all(math.isfinite(v[k]) and 50<v[k]<160 for k in ("ortg","drtg","pace")),"invalid rates "+t)
    receipts=r["all_game_receipts"]
    require(len(receipts)==r["raw"]==len({x["id"] for x in receipts}),"receipt identity coverage")
    require(sum(bool(x["mismatches"]) for x in receipts)==r["excluded"],"receipt quarantine reconciliation")
    for x in receipts:
        require(len(x["teams"])==2 and set(x["teams"])<=teams and x["date"]<=r["through"],"receipt identity")
        require(x["independent"] in ("BSL","NBA_PDF"),"no independent full-field source")
        if x["independent"]=="NBA_PDF":
            require(x["pdf"] and len(x["pdf"]["sha256"])==64,"PDF receipt")
        else:
            require(len(r["source_hashes"].get("bsl",""))==64,"BSL receipt")
        if x["acquisition"]=="ESPN_CSV":
            require(len(r["source_hashes"].get("espn_csv",""))==64,"CSV receipt")
        elif x["acquisition"]=="ESPN_LIVE":
            require(x["live"] and len(x["live"]["sha256"])==64,"live receipt")
        else:raise ValueError("unknown source")
    run_id=os.environ.get("GITHUB_RUN_ID","local")
    run_attempt=os.environ.get("GITHUB_RUN_ATTEMPT","1")
    require(run_id.isdecimal() and run_attempt.isdecimal(),"only CI may publish")
    out=ROOT/"published/continuity_shadow"
    out.mkdir(parents=True,exist_ok=True)
    name=r["through"]+"-"+run_id+"-"+run_attempt
    snapshot={"schema_version":"nba-espn-first-continuity-shadow-v1","status":"SHADOW_PASS_NOT_PRODUCTION","data_through_nba_date":r["through"],"raw_completed_games":r["raw"],"accepted_games":r["accepted"],"excluded_games":r["excluded"],"teams":r["teams"],"independent_box_team_rows_checked":2*r["raw"],"core_fields_verified_per_team":8,"source_verification_scope":"ESPN CSV or ESPN live against BSL or official NBA PDF; NBA Stats diagnostic only; ESPN channels not independent","source_counts":r["source_counts"],"acquisition_counts":r["acquisition_counts"],"independent_counts":r["independent_counts"],"source_hashes":r["source_hashes"],"baseline_snapshot_parity":r["baseline_snapshot_parity"],"target_days":{d:{k:v for k,v in x.items() if k!="receipts"} for d,x in r["target_days"].items()},"excluded_game_receipts":r["quarantine"],"full_report_sha256":sha(raw),"workflow_run_id":run_id,"workflow_run_attempt":run_attempt,"generated_at_utc":dt.datetime.now(dt.timezone.utc).isoformat(),"production_pointer_advanced":False}
    payload=(json.dumps(snapshot,indent=2,sort_keys=True,allow_nan=False)+"\n").encode()
    file=out/(name+"-"+sha(payload)[:12]+".json")
    require(not file.exists(),"immutable snapshot exists")
    file.write_bytes(payload)
    index={"status":snapshot["status"],"data_through_nba_date":r["through"],"raw_completed_games":r["raw"],"accepted_games":r["accepted"],"excluded_games":r["excluded"],"json_path":str(file.relative_to(ROOT)),"json_sha256":sha(payload),"full_report_sha256":sha(raw),"workflow_run_id":run_id,"workflow_run_attempt":run_attempt,"production_pointer_advanced":False}
    require(sha(file.read_bytes())==index["json_sha256"],"digest verification")
    (out/"index.json").write_text(json.dumps(index,indent=2,sort_keys=True)+"\n")
    print(json.dumps(index,indent=2))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("report",type=Path);publish(p.parse_args().report)
