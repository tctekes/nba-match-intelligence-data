#!/usr/bin/env python3
"""ESPN-first continuity SHADOW. Never changes the daily accepted index.
Independent full-eight BSL or official scorer PDF, never ESPN vs ESPN alone.
"""
import argparse, collections, concurrent.futures, csv, datetime as dt, hashlib, io, json, re, sys, time
from pathlib import Path
from zoneinfo import ZoneInfo
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools/task08"))
import cloud_capture_candidate as capture
import independent_core_fields as independent
import multi_source_recovery as recovery
import build_accepted_candidate as old
import static_snapshot as validation
import nba_baseline_v01 as model
NY=ZoneInfo("America/New_York")
FIELDS=list(model.FIELDS)
BASE=recovery.BASE
PDF="https://statsdmz.nba.com/pdfs/"
DAY0=dt.date(2026,10,1)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def read(url,limit=16000000):
    raw,status=capture.acquire(url,limit=limit)
    if status!=200:raise ValueError("non-200 "+url)
    return raw
def csv_source(url):
    raw=read(url)
    return validation.rows(raw.decode("utf-8-sig")),sha(raw)
def intfield(v):
    if not re.fullmatch(r"\d+",str(v)) or not 0<=int(v)<=250:raise ValueError("invalid count "+str(v))
    return int(v)
def fields(row):return {k:intfield(row[k]) for k in FIELDS}
def make_pair(day,stats,scores):
    if set(stats)!=set(scores) or len(scores)!=2 or len(set(scores.values()))!=2:raise ValueError("invalid two-team identity or final")
    out=[]
    for t in sorted(scores):
        other=next(k for k in scores if k!=t)
        r=dict(season="2026-27",game_date=day,team=t,opponent=other,points=str(scores[t]),opponent_points=str(scores[other]))
        r.update({k:str(intfield(stats[t][k])) for k in FIELDS})
        out.append(r)
    model.validate_pair(out)
    return out
def diff(a,b):
    return {t:{k:[a[t][k],b[t][k]] for k in FIELDS if a[t][k]!=b[t][k]} for t in a if a[t]!=b[t]}
def normalize_name(s):
    s=re.sub(r"[^a-z0-9]","",s.lower())
    return s.replace("losangelesclippers","laclippers")
def parse_pdf(text,day,away,home,names,scores):
    if "OFFICIAL SCORER'S REPORT" not in text or "FINAL BOX" not in text:raise ValueError("not final official report")
    d=dt.date.fromisoformat(day)
    if not re.search(r"\b"+d.strftime("%B")+r"\s+"+str(d.day)+r",\s+"+str(d.year)+r"\b",text):raise ValueError("PDF date mismatch")
    sections=re.split(r"(?m)^\s*(VISITOR|HOME):\s*",text)
    if len(sections)!=5 or sections[1]!="VISITOR" or sections[3]!="HOME":raise ValueError("PDF team sections invalid")
    data={}; turnover={}
    for team,block in ((away,sections[2]),(home,sections[4])):
        header=block.splitlines()[0]
        name=re.sub(r"\s*\(\d+-\d+\)\s*$","",header).strip()
        if normalize_name(name)!=normalize_name(names[team]):raise ValueError("PDF team identity mismatch "+team+" "+name)
        totals=re.findall(r"(?m)^\s*(\d{3}:\d{2})\s+((?:-?\d+[ \t]+){15}-?\d+)\s*$",block)
        to=re.findall(r"\bTOT\s+TO:\s*(\d+)\s*\(",block)
        # Only the first team's section has no period footer; the second can
        # contain other words but exactly one official TOT TO field.
        if len(totals)!=1 or len(to)!=1:raise ValueError("PDF totals ambiguous "+team)
        mins,nums=totals[0]; a=list(map(int,nums.split()))
        if len(a)!=16 or int(mins.split(":")[0])<240 or a[-1]!=scores[team]:raise ValueError("PDF final score/minutes mismatch "+team)
        if a[6]+a[7]!=a[8]:raise ValueError("PDF rebound sum mismatch")
        total=intfield(to[0]);player=intfield(a[12])
        if total<player:raise ValueError("PDF negative team turnovers")
        data[team]=dict(zip(FIELDS,[a[0],a[1],a[2],a[3],a[4],a[5],a[6],total]))
        turnover[team]={"player":player,"team":total-player,"total":total}
    make_pair(day,data,scores)
    return data,turnover
def pdf_fields(event):
    from pypdf import PdfReader
    day,away,home,names,scores=event["day"],event["away"],event["home"],event["names"],event["scores"]
    stamp=day.replace("-","")
    url=PDF+stamp+"/"+stamp+"_"+away+home+".pdf"
    raw=read(url,2000000)
    if not raw.startswith(b"%PDF"):raise ValueError("not PDF "+url)
    data,turnover=parse_pdf(PdfReader(io.BytesIO(raw)).pages[0].extract_text(),day,away,home,names,scores)
    return data,turnover,{"url":url,"sha256":sha(raw)}
def espn_release_pair(pair,event):
    if len(pair)!=2:raise ValueError("ESPN release missing game pair")
    out={};turnover={}
    for r in pair:
        t=model.norm(r["team_abbreviation"])
        if t in out or t not in event["scores"] or r["game_date"]!=event["day"]:raise ValueError("ESPN release identity/date")
        if r["team_home_away"]!=("home" if t==event["home"] else "away") or intfield(r["team_score"])!=event["scores"][t]:raise ValueError("ESPN release side/score")
        out[t]={k:intfield(r[v]) for k,v in model.FIELDS.items()}
        p=intfield(r["turnovers"]);q=intfield(r["team_turnovers"])
        if p+q!=out[t]["turnovers"]:raise ValueError("ESPN total turnover decomposition")
        turnover[t]={"player":p,"team":q,"total":p+q}
    make_pair(event["day"],out,event["scores"])
    return out,turnover
def live_fields(event):
    url=independent.ESPN_SUMMARY+"?event="+event["id"]
    raw=read(url)
    doc=json.loads(raw)
    entries=doc["boxscore"]["teams"]
    out={};turnover={}
    for r in entries:
        t=model.norm(r["team"]["abbreviation"])
        if t in out:raise ValueError("duplicate live team")
        out[t]=independent.espn_team_fields(r)
        stats={x["name"]:x.get("displayValue") for x in r["statistics"]}
        if "turnovers" in stats and "teamTurnovers" in stats:
            p=intfield(stats["turnovers"]);q=intfield(stats["teamTurnovers"])
            if p+q!=out[t]["turnovers"]:raise ValueError("ESPN live turnover decomposition")
            turnover[t]={"player":p,"team":q,"total":p+q}
    if len(entries)!=2:raise ValueError("live team count")
    make_pair(event["day"],out,event["scores"])
    return out,turnover,{"url":url,"sha256":sha(raw)}
def scoreboard(through):
    docs={};events={};receipts={}
    for i in range((through-DAY0).days+1):
        day=(DAY0+dt.timedelta(days=i)).isoformat()
        url=capture.SCORE+"?dates="+day.replace("-","")+"&seasontype=2&limit=100"
        raw=read(url);doc=json.loads(raw);docs[day]=doc;receipts[day]=sha(raw)
        if not isinstance(doc.get("events"),list) or not doc.get("leagues"):raise ValueError("incomplete scoreboard")
        for e in doc["events"]:
            if int(e["season"]["type"])!=2:continue
            c=e["competitions"][0]
            if any("championship" in n.get("headline","").lower() for n in c.get("notes",[])):continue
            ts=dt.datetime.fromisoformat(e["date"].replace("Z","+00:00"))
            if ts.astimezone(NY).date().isoformat()!=day:raise ValueError("scoreboard date")
            status=e["status"]["type"]
            if not status["completed"]:
                if status["name"] not in ("STATUS_POSTPONED","STATUS_CANCELED"):raise ValueError("unclosed prior date "+day)
                continue
            sides={x["homeAway"]:x for x in c["competitors"]}
            if set(sides)!={"home","away"} or len(c["competitors"])!=2:raise ValueError("scoreboard sides")
            home,away=(model.norm(sides[x]["team"]["abbreviation"]) for x in ("home","away"))
            if home==away or not {home,away}<=set(model.TEAMS):raise ValueError("scoreboard teams")
            k=(day,tuple(sorted((away,home))))
            if k in events:raise ValueError("duplicate event")
            events[k]={"day":day,"id":str(e["id"]),"home":home,"away":away,"names":{model.norm(x["team"]["abbreviation"]):x["team"]["displayName"] for x in sides.values()},"scores":{model.norm(x["team"]["abbreviation"]):intfield(x["score"]) for x in sides.values()}}
    if len({e["id"] for e in events.values()})!=len(events):raise ValueError("duplicate ESPN ID")
    return docs,events,receipts
def current():
    cutoff=dt.datetime.now(dt.timezone.utc)
    through=cutoff.astimezone(NY).date()-dt.timedelta(days=1)
    if through<dt.date(2026,12,1):raise ValueError("Dec 1 not yet closed")
    docs,events,score_receipts=scoreboard(through)
    manifest={};unavailable={}
    def optional(label,url):
        try:
            rows,h=csv_source(url);manifest[label]=h;return rows
        except Exception as exc:
            unavailable[label]=str(exc);return []
    e_rows=optional("espn_csv",recovery.ESPN_RELEASE)
    b_rows=optional("bsl",capture.GAMES)
    n_rows=optional("nba_stats",recovery.NBA_RELEASE)
    e=collections.defaultdict(list)
    for r in e_rows:
        if r["season"]=="2027" and r["season_type"]=="2" and r["game_date"]<=str(through):e[r["game_id"]].append(r)
    try:
        b=old.groups_of_pairs([r for r in b_rows if r["game_date"]<=str(through)]) if b_rows else {}
    except (ValueError,KeyError,AssertionError) as exc:
        # A structurally invalid optional source supplies no verification.
        unavailable["bsl_schema"]=str(exc);b={}
    try:
        official=recovery.source_index(n_rows,"game_id","season","2027","season_type_id","2") if n_rows else {}
        nlookup=recovery.official_index(official)
    except (ValueError,KeyError,AssertionError) as exc:
        unavailable["nba_stats_schema"]=str(exc);official={};nlookup={}
    if set(b)-set(events) or set(e)-{v["id"] for v in events.values()}:raise ValueError("source completed-game universe conflicts")
    forced_dates={"2026-11-30","2026-12-01"}
    def one(item):
        k,event=item
        rel,rel_to=(None,None)
        if event["id"] in e:rel,rel_to=espn_release_pair(e[event["id"]],event)
        live,live_to,live_receipt,live_error=None,None,None,None
        try:
            live,live_to,live_receipt=live_fields(event)
        except OSError as exc:
            # CSV + independent full-eight verification remains a valid path.
            # Invalid/malformed live content is deliberately NOT swallowed.
            if rel is None:raise
            live_error=str(exc)
        chosen=rel if rel is not None else live
        errors={}
        if rel is not None and live is not None and diff(rel,live):errors["espn_csv_vs_live"]=diff(rel,live)
        if rel_to and live_to and rel_to!=live_to:errors["espn_csv_vs_live_turnover_components"]=[rel_to,live_to]
        if k in b:
            by={r["team"]:fields(r) for r in b[k]}
            if {r["team"]:intfield(r["points"]) for r in b[k]}!=event["scores"]:raise ValueError("BSL score mismatch")
            if diff(chosen,by):errors["espn_vs_bsl"]=diff(chosen,by)
        else:by=None
        pdf_receipt=None;pdf_to=None
        if by is None or event["day"] in forced_dates:
            pdf,pdf_to,pdf_receipt=pdf_fields(event)
            if diff(chosen,pdf):errors["espn_vs_pdf"]=diff(chosen,pdf)
            if rel_to and rel_to!=pdf_to:errors["espn_csv_vs_pdf_turnover_components"]=[rel_to,pdf_to]
            if live_to and live_to!=pdf_to:errors["espn_live_vs_pdf_turnover_components"]=[live_to,pdf_to]
        # NBA Stats is optional diagnostic only: known definition differs.
        match=(tuple(sorted(event["scores"].items())),event["home"])
        candidates=nlookup.get(match,[])
        nba_diff=None
        if len(candidates)==1:
            _,n=candidates[0]
            nba_diff={t:{f:[chosen[t][f],intfield(n[t][col])] for f,col in recovery.NBA_FIELDS.items() if chosen[t][f]!=intfield(n[t][col])} for t in chosen}
            nba_diff={t:d for t,d in nba_diff.items() if d}
        scenarios={}
        if pdf_receipt:
            # Execute the source-selection and independent verification gates
            # on the captured real data with selected sources deliberately absent.
            # These counterfactual receipts never override observed conflicts.
            for label,source,source_to in (("no_bsl_or_nba_stats",chosen,rel_to if rel is not None else live_to),("all_three_csv_unavailable",live,live_to),("live_unavailable",rel,rel_to)):
                if source is None:
                    scenarios[label]={"status":"UNAVAILABLE","mismatches":{}}
                    continue
                make_pair(event["day"],source,event["scores"])
                conflicts=diff(source,pdf)
                if source_to and source_to!=pdf_to:conflicts["turnover_components"]=[source_to,pdf_to]
                scenarios[label]={"status":"QUARANTINE" if conflicts else "PASS","mismatches":conflicts}
        return k,make_pair(event["day"],chosen,event["scores"]),{"id":event["id"],"date":event["day"],"teams":list(k[1]),"acquisition":"ESPN_CSV" if rel is not None else "ESPN_LIVE","independent":"NBA_PDF" if pdf_receipt else "BSL","live":live_receipt,"live_error":live_error,"pdf":pdf_receipt,"pdf_turnovers":pdf_to,"csv_turnovers":rel_to,"live_turnovers":live_to,"nba_stats_diagnostic_diff":nba_diff,"outage_scenarios":scenarios,"mismatches":errors}
    groups={};receipts={};excluded={}
    # Bounded concurrency with existing transport retries. No source data is fabricated.
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for k,pair,receipt in pool.map(one,sorted(events.items())):
            groups[k]=pair;receipts[k]=receipt
            if receipt["mismatches"]:excluded[k]=receipt
    scores={validation.key(k[0],*k[1]):{r["team"]:float(r["points"]) for r in pair} for k,pair in groups.items()}
    count=validation.coverage({"scores":scores,"latest":max(k[0] for k in groups)},docs,cutoff)
    if count!=len(groups) or len(excluded)>min(old.LIMIT_EXCLUSIONS,max(1,int(count*old.LIMIT_RATIO))):raise ValueError("coverage/quarantine gate")
    teams,accepted=old.accepted_aggregates(groups,excluded)
    if accepted+len(excluded)!=count or sum(x["n"] for x in teams.values())!=2*accepted:raise ValueError("aggregate reconciliation")
    days={}
    for day in ("2026-11-30","2026-12-01"):
        rs=[r for k,r in receipts.items() if k[0]==day]
        if not rs or any(not r["pdf"] for r in rs):raise ValueError("target day PDF coverage")
        days[day]={"games":len(rs),"accepted":sum(not r["mismatches"] for r in rs),"csv":sum(r["acquisition"]=="ESPN_CSV" for r in rs),"live":sum(r["acquisition"]=="ESPN_LIVE" for r in rs),"pdf_verified":sum(not r["mismatches"] for r in rs),"outage_scenarios":{label:dict(collections.Counter(r["outage_scenarios"][label]["status"] for r in rs)) for label in ("no_bsl_or_nba_stats","all_three_csv_unavailable","live_unavailable")},"receipts":rs}
    # Scenario results are counterfactual source masks, not permission to
    # unquarantine observed source conflicts.
    ref_path=ROOT/"published/accepted_candidates/2026-11-29-accepted-00d10364f272.json"
    ref_raw=ref_path.read_bytes()
    if sha(ref_raw)!="00d10364f2723ab4fe0d81d2afc6e0b93e7f4e2fbe6002e05f8db05e1da5af69":raise ValueError("reference snapshot SHA mismatch")
    ref=json.loads(ref_raw)
    earlier={k:p for k,p in groups.items() if k[0]<="2026-11-29"}
    earlier_rates,earlier_n=old.accepted_aggregates(earlier,excluded)
    delta=max(abs(earlier_rates[t][field]-ref["teams"][t][field]) for t in model.TEAMS for field in ("ortg","drtg","pace"))
    gp_equal=all(earlier_rates[t]["n"]==ref["teams"][t]["n"] for t in model.TEAMS)
    parity={"through":"2026-11-29","accepted":earlier_n,"reference_accepted":ref["accepted_games"],"team_gp_equal":gp_equal,"max_rate_abs_delta":delta,"pass":earlier_n==ref["accepted_games"] and gp_equal and delta<1e-10}
    if not parity["pass"]:raise ValueError("existing snapshot input parity failed "+str(parity))
    report={"status":"SHADOW_PASS_NOT_PRODUCTION","through":max(k[0] for k in groups),"raw":count,"accepted":accepted,"excluded":len(excluded),"teams":teams,"gp":sum(x["n"] for x in teams.values()),"source_hashes":manifest,"optional_source_errors":unavailable,"source_counts":{"bsl":len(b),"espn_csv":len(e),"nba_stats":len(official)},"scoreboard_hashes":score_receipts,"acquisition_counts":dict(collections.Counter(r["acquisition"] for r in receipts.values())),"independent_counts":dict(collections.Counter(r["independent"] for r in receipts.values())),"target_days":days,"baseline_snapshot_parity":parity,"quarantine":[r for r in excluded.values()],"all_game_receipts":[r for r in receipts.values()]}
    return report
def historical():
    archive=json.loads((ROOT/"research/datasets/historical_accepted_games_2023_2026.json").read_text())
    reports={}
    for y in range(2023,2027):
        short=f"{y-1}-{str(y)[2:]}"
        bs,bh=csv_source("https://www.boxscorelab.com/downloads/"+short+"-team-game-results.csv")
        es,eh=csv_source(BASE+f"espn_nba_team_boxscores/team_box_{y}.csv")
        sch,sh=csv_source(BASE+f"espn_nba_schedules/nba_schedule_{y}.csv")
        b=old.groups_of_pairs(bs); e=collections.defaultdict(list)
        for r in es:
            if r["season"]==str(y) and r["season_type"]=="2":e[r["game_id"]].append(r)
        accepted=[];conflicts=[];seen=set()
        for s in sch:
            if s["season_type"]!="2" or s["status_type_completed"].lower()!="true" or "championship" in s.get("notes_headline","").lower():continue
            home,away=model.norm(s["home_abbreviation"]),model.norm(s["away_abbreviation"])
            if not {home,away}<=set(model.TEAMS):continue
            day=s["game_date"];k=(day,tuple(sorted((home,away))))
            if k in seen:raise ValueError("historical duplicate game")
            seen.add(k)
            ev={"id":s["game_id"],"day":day,"home":home,"away":away,"scores":{home:intfield(s["home_score"]),away:intfield(s["away_score"])}}
            # BSL is the independent reference. Do not replace a conflicting row.
            try:
                a,t=espn_release_pair(e[ev["id"]],ev)
                by={r["team"]:fields(r) for r in b[k]}
                if {r["team"]:intfield(r["points"]) for r in b[k]}!=ev["scores"] or diff(a,by):raise ValueError("independent parity")
                pair=make_pair(day,a,ev["scores"])
                pos=lambda r:float(r["field_goal_attempts"])+.44*float(r["free_throw_attempts"])-float(r["offensive_rebounds"])+float(r["turnovers"])
                p=(pos(pair[0])+pos(pair[1]))/2
                accepted.append([ev["id"],day,s["date"],home,away,s["neutral_site"].lower()=="true",float(ev["scores"][home]),float(ev["scores"][away]),p,48+5*(int(float(s["status_period"]))-4)])
            except (KeyError,ValueError) as exc:conflicts.append({"id":ev["id"],"reason":str(exc)})
        accepted.sort(key=lambda r:(r[1],r[2],r[0]))
        if seen!=set(b):raise ValueError("historical universe differs "+str(y))
        reference=archive["seasons"][str(y)]
        if accepted!=reference:raise ValueError("historical accepted rows differ "+str(y)+" "+str(len(accepted))+"/"+str(len(reference)))
        reports[str(y)]={"raw":len(seen),"accepted":len(accepted),"excluded":len(conflicts),"exact_archived_game_input_parity":True,"sha256":{"bsl":bh,"espn":eh,"schedule":sh}}
    return reports
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--mode",choices=("current","history"),required=True);ap.add_argument("--output",type=Path,required=True);args=ap.parse_args()
    report=current() if args.mode=="current" else historical()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2,sort_keys=True,allow_nan=False)+"\n")
    if args.mode=="current":
        print(json.dumps({k:v for k,v in report.items() if k not in ("all_game_receipts","teams","scoreboard_hashes","target_days")},indent=2))
        print(json.dumps({d:{k:v for k,v in a.items() if k!="receipts"} for d,a in report["target_days"].items()},indent=2))
    else:print(json.dumps(report,indent=2))
