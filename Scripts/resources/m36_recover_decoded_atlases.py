#!/usr/bin/env python3
"""M36: decode uniquely evidenced original G1T payloads, including missing aliases."""
import argparse,hashlib,json,os,re
from collections import Counter,defaultdict
from pathlib import Path
import numpy as np
from Scripts.resources.m34_missing_image_recovery import rows,write,dump,thumb,R,T,M
from Scripts.resources.g1t_to_png import parse_texinfo,parse_g1t
from Scripts.resources.export_native_misc_samples import export

M35=Path("build/m35")
OUT=Path("build/m36")
REG=R/"Pokemon/NativeRecoveryM25/m25_8_complete_native_629_kids_icon_source_index.csv"
def plan():
    OUT.mkdir(parents=True,exist_ok=True)
    inventory=rows(M35/"rdb-resource-inventory.csv")
    by=defaultdict(list)
    for x in inventory:by[(x["type"],x["name_hash"])].append(x)
    misc=rows(T/"Indexes/native_misc_texture_index.csv")
    unresolved=rows(M35/"unresolved-misc-rdb-candidates.csv")
    links=defaultdict(set)
    for x in rows(T/"Indexes/layout-textures.tsv","\t"):
        if x["g1t_hash"]!="00000000":links[x["texinfo_hash"].lower()].add(x["g1t_hash"].lower())
    registry=rows(REG)
    known={(x["texinfo_hash"],x["g1t_hash"]) for x in registry}
    selected=[];review=[];keys=set()
    def consider(th,idx,label,source_kind,expected_tex=None):
        gh=sorted(links[th])
        t=by["texinfo",th];g=by["g1t",gh[0]] if len(gh)==1 else []
        if expected_tex:t=[x for x in t if x["selected_path"]==expected_tex]
        status="NO_UNIQUE_TYPED_RESOURCE_PAIR"
        if len(gh)==1 and len(t)==len(g)==1 and t[0]["selected_path"] and g[0]["selected_path"]:
            if (th,gh[0]) in known and source_kind=="pokemon":
                status="ALREADY_IN_629_SOURCE_REGISTRY"
            elif (t[0]["platform_flags"]!=g[0]["platform_flags"]):
                status="PLATFORM_FLAG_MISMATCH_REVIEW"
            else:
                key=(t[0]["selected_path"],str(idx),g[0]["selected_path"])
                if key in keys:raise ValueError("duplicate decode key")
                keys.add(key)
                selected.append({"source_kind":source_kind,"texture_name":label,"record_index":str(idx),
                   "texinfo":t[0],"g1t":g[0],"layout_evidence":"PINNED_LAYOUT_INDEX_UNIQUE_TYPED_RDB_PAIR"})
                status="READY_FOR_ORIGINAL_BYTE_VALIDATION"
        review.append({"source_kind":source_kind,"texture_name":label,"texinfo_hash":th,"record_index":idx,
            "g1t_hashes":";".join(gh),"texinfo_matches":len(t),"g1t_matches":len(g),"status":status})
    for x in misc:
        if x["status"]=="INDEXED_ORIGINAL_TEXINFO_G1T_PAIR":continue
        consider(x["texinfo_hash"],x["record_index"],x["texture_name"],"misc",x["texinfo_path"].removeprefix("./"))
    for x in rows(M35/"unindexed-texinfo-sprites.csv"):
        if x["pokemon_label_candidate"]=="1":
            consider(x["texinfo_hash"],x["sprite_record_index"],x["texture_name"],"pokemon",x["source_path"])
    assert len(review)==418+150
    for h,n in (("93663af2",246),("8ba71e46",65)):
        actual=sum(x["texinfo"]["name_hash"]==h for x in selected)
        assert actual==n,(h,actual,n)
    paths=sorted({x[k]["selected_path"] for x in selected for k in ("texinfo","g1t")})
    (OUT/"sparse-paths.txt").write_text("".join("/"+p+"\n" for p in paths),encoding="utf-8")
    dump(OUT/"decode-plan.json",selected)
    write(OUT/"source-pair-review.csv",review,list(review[0]))
    summary={"review_rows":len(review),"planned":len(selected),"planned_by_kind":dict(Counter(x["source_kind"] for x in selected)),
      "review_status_counts":dict(Counter(x["source_kind"]+":"+x["status"] for x in review)),"distinct_original_payload_paths":len(paths),
      "priority_93663af2":246,"priority_8ba71e46":65}
    dump(OUT/"plan-summary.json",summary);print(json.dumps(summary,indent=2))

def materialize(row):
    p=Path(row["selected_path"]);raw=p.read_bytes()
    if len(raw)!=int(row["unpacked_bytes"]):raise ValueError("original RDB unpacked size mismatch")
    if hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()!=row["git_blob_sha"]:raise ValueError("pinned Git blob mismatch")
    h=hashlib.sha256(raw).hexdigest()
    # Stage a correctly named local alias, without modifying original extracted files.
    name=f"{row['catalog']}_{int(row['record_index']):06d}_{row['name_hash']}.{row['type']}"
    alias=OUT/"staged"/row["fdata"]/name
    alias.parent.mkdir(parents=True,exist_ok=True)
    if not alias.exists():os.link(p,alias)
    if row["type"]=="texinfo":parse_texinfo(raw)
    else:
        platform,_=parse_g1t(raw)
        if platform!=0x18:raise ValueError("not native Ounce G1T")
    return alias,h

def decode():
    plan=json.loads((OUT/"decode-plan.json").read_text())
    ready=[];bad=[];provenance={};cache={};source_index={}
    for x in plan:
        try:
            got=[]
            for kind in ("texinfo","g1t"):
                rec=x[kind];p=rec["selected_path"]
                if p not in cache:cache[p]=materialize(rec)
                got.append(cache[p])
            (tp,ts),(gp,gs)=got
            if str(tp) not in source_index:source_index[str(tp)]=parse_texinfo(tp.read_bytes())
            rec=source_index[str(tp)][int(x["record_index"])]
            if rec["name"]!=x["texture_name"] or rec["uv_status"]!="RECT_OK":raise ValueError("source name/UV mismatch")
            th=x["texinfo"]["name_hash"];gh=x["g1t"]["name_hash"]
            row={"texture_name":rec["name"],"category_candidate":x["source_kind"],"texinfo_hash":th,"g1t_hash":gh,
                 "texinfo_path":str(tp),"g1t_path":str(gp),"record_index":str(rec["record_index"]),
                 "layer":str(rec["texture_layer_raw_u32"]),**{f"uv_{k}":str(rec[k]) for k in ("u0","v0","u1","v1")}}
            key=(th,gh,row["record_index"])
            if key in provenance:raise ValueError("duplicate output identity")
            provenance[key]={"source_kind":x["source_kind"],"original_texinfo_path":x["texinfo"]["selected_path"],
                "original_texinfo_sha256":ts,"original_g1t_path":x["g1t"]["selected_path"],"original_g1t_sha256":gs,
                "layout_evidence":x["layout_evidence"]}
            ready.append(row)
        except (OSError,ValueError,IndexError,KeyError) as e:
            bad.append({"source_kind":x["source_kind"],"texture_name":x["texture_name"],"texinfo_hash":x["texinfo"]["name_hash"],"record_index":x["record_index"],"reason":str(e)})
    if not ready:raise ValueError("no original source pairs validated")
    # Separate batches keep contact sheets and in-memory atlas cache bounded.
    result=[]
    for i in range(0,len(ready),80):
        dest=OUT/"decoded"/f"batch_{i//80:02d}"
        export(ready[i:i+80],dest)
        for row in rows(dest/"misc_native_sample_manifest.csv"):
            k=(row["texinfo_hash"],row["g1t_hash"],row["record_index"])
            result.append({**row,**provenance[k]})
    assert len(result)+len(bad)==len(plan)
    write(OUT/"recovered-images.csv",result,list(result[0]))
    write(OUT/"source-validation-failures.csv",bad,["source_kind","texture_name","texinfo_hash","record_index","reason"])
    # Review recovered candidates only; do not assign NPC identity by visual score.
    roster=rows(M/"m26_62_third_party_portrait_roster.csv")
    assert len(roster)==62
    candidates=[];seen=set()
    for row in result:
        if not row["png_path"] or row["png_sha256"] in seen:continue
        seen.add(row["png_sha256"])
        im=thumb(Path(row["png_path"]))
        if im is not None:candidates.append((row,im))
    comparisons=[]
    if candidates:
        matrix=np.stack([v for _,v in candidates])
        for x in roster:
            q=thumb(Path(x["reference_png"]))
            if q is None:raise ValueError("invalid reference")
            d=np.mean(np.abs(matrix-q),axis=1)/255.0
            order=np.argsort(d,kind="stable")
            best=float(d[order[0]]);gap=float(d[order[1]]-best) if len(order)>1 else 0
            for rank,j in enumerate(order[:5],1):
                c=candidates[int(j)][0]
                comparisons.append({"portrait_reference_id":x["reference_pokohex_portrait_id"],"rank":rank,"texture_name":c["texture_name"],
                 "texinfo_hash":c["texinfo_hash"],"g1t_hash":c["g1t_hash"],"png_path":c["png_path"],
                 "png_sha256":c["png_sha256"],"mae":float(d[j]),"best_gap":gap,
                 "review_candidate":int(rank==1 and best<=.015 and gap>=.015)})
    write(OUT/"portrait-recovered-review.csv",comparisons,["portrait_reference_id","rank","texture_name","texinfo_hash","g1t_hash","png_path","png_sha256","mae","best_gap","review_candidate"])
    good=[x for x in result if x["png_path"]]
    summary={**json.loads((OUT/"plan-summary.json").read_text()),"source_validation_failures":len(bad),
      "png_decode_failures":len(result)-len(good),"decoded_png_candidates":len(good),
      "decoded_by_kind":dict(Counter(x["source_kind"] for x in good)),
      "decoded_93663af2":sum(x["texinfo_hash"]=="93663af2" for x in good),
      "decoded_8ba71e46":sum(x["texinfo_hash"]=="8ba71e46" for x in good),
      "portrait_visual_review_candidates":sum(x["review_candidate"] for x in comparisons),
      "native_gameplay_identity_verified":False}
    dump(OUT/"summary.json",summary);print(json.dumps(summary,indent=2))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--plan",action="store_true");a=p.parse_args()
    if a.plan:plan()
    else:decode()
