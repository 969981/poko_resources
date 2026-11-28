#!/usr/bin/env python3
"""M34: expand missing image search without inventing item or villager IDs."""
import argparse,csv,hashlib,json,re,subprocess
from pathlib import Path
from collections import Counter,defaultdict
from PIL import Image
import numpy as np

R=Path("UnPack/2.0.1/Resources")
T=R/"Textures"
M=R/"Villagers/Native_2.0.1/M26"
I=R/"Items/Native_2.0.1"
OUT=Path("build/m34")
def rows(p,delimiter=","):
    with p.open(encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f,delimiter=delimiter))
def write(p,records,fields):
    with p.open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(records)
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def dump(p,obj):p.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
def item_id(name):
    m=re.fullmatch(r"item_(\d+)(?:_.*)?",name,re.I)
    return int(m.group(1)) if m else None
def hpath(path):return Path(path).stem.rsplit("_",1)[-1].lower()
def thumb(p):
    with Image.open(p) as im:
        im=im.convert("RGBA")
        if min(im.size)<8 or im.getchannel("A").getbbox() is None:return None
        return np.asarray(im.resize((32,32),Image.Resampling.LANCZOS),dtype=np.int16).reshape(-1)
def get_plan():
    items=rows(I/"native_item_catalog.csv")
    have={int(x["item_id"]) for x in rows(I/"native_icon_complete_catalog.csv")}
    missing={int(x["item_id"]):x for x in items if x["zhs"] not in ("","(Empty)") and int(x["item_id"]) not in have}
    assert len(items)==4600 and len(have)==1615 and len(missing)==2040
    raw={int(x["item_id"]):x for x in rows(I/"native_item_raw_fields.csv")}
    tex=rows(T/"texinfo_names.csv")
    layout=rows(T/"Indexes/layout-textures.tsv","\t")
    misc=rows(T/"Indexes/native_misc_texture_index.csv")
    assert len(tex)==7566 and len(misc)==4348
    tree=set(subprocess.check_output(["git","ls-tree","-r","--name-only","HEAD"],text=True).splitlines())
    # Full-tree lookup, not restricted to the old primary-pack inventory.
    g1t=defaultdict(list)
    for path in sorted(tree):
        if path.endswith(".g1t") and "/KIDS_PLATFORM_OUNCE/" in path:
            g1t[hpath(path)].append(path)
    pairs=defaultdict(list)
    for row in layout:
        if row["texinfo_hash"]!="00000000" and row["g1t_hash"]!="00000000":
            pairs[row["texinfo_hash"].lower()].append(row)
    by_id=defaultdict(list);selected=[];unresolved=[]
    def inspect(row,kind,iid=None):
        th=row["texinfo_hash"];tp=row["texinfo_path"].removeprefix("./")
        edges=pairs[th];paths=[]
        for e in edges:
            paths.extend((e,p) for p in g1t[e["g1t_hash"].lower()])
        # Require a unique original object edge and physical G1T, correct UV, no fallback guessed by hash.
        if len(edges)==1 and len(paths)==1 and tp in tree and row["uv_status"]=="RECT_OK":
            e,gp=paths[0]
            new={**row,"texinfo_path":tp,"g1t_path":gp,"g1t_hash":e["g1t_hash"].lower(),
                 "category_candidate":kind}
            selected.append(new)
            status="EXACT_SOURCE_PAIR_READY_FOR_DECODE"
        else:status="UNRESOLVED_OR_AMBIGUOUS_SOURCE"
        unresolved.append({"kind":kind,"item_id":iid if iid is not None else "",
            "texture_name":row["texture_name"],"texinfo_hash":th,"texinfo_path":tp,"record_index":row["record_index"],
            "edge_count":len(edges),"physical_g1t_candidates":len(paths),"source_paths":";".join(p for _,p in paths),"status":status})
        return status
    for row in tex:
        iid=item_id(row["texture_name"])
        if iid not in missing:continue
        t=row["texinfo_path"].removeprefix("./")
        entry={"texture_name":row["texture_name"],"texinfo_path":t,"texinfo_hash":hpath(t),
          "record_index":row["record_index"],"layer":row["texture_layer_raw_u32"],"uv_status":row["uv_status"],
          **{f"uv_{k}":row[f"atlas_{k}"] for k in ("u0","v0","u1","v1")}}
        by_id[iid].append(inspect(entry,"missing_named_item_filename_candidate",iid))
    for row in misc:
        if row["status"]!="INDEXED_ORIGINAL_TEXINFO_G1T_PAIR":inspect(row,"unresolved_misc_source")
    missing_rows=[]
    for iid,row in sorted(missing.items()):
        missing_rows.append({"item_id":iid,"name_zhs":row["zhs"],"name_en":row["en"],
          "raw_0x26":raw[iid]["category_candidate_u8_at_0x26"],"exact_native_filename_rows":len(by_id.get(iid,[])),
          "decode_ready_rows":by_id.get(iid,[]).count("EXACT_SOURCE_PAIR_READY_FOR_DECODE"),
          "status":"EXACT_LABEL_CANDIDATE_REVIEW" if by_id.get(iid) else "NO_EXACT_ITEM_LABEL_IN_INDEX"})
    # Preserve distinct source-qualified records; reject collisions.
    keys=[(x["texinfo_path"],x["record_index"],x["g1t_path"],x["layer"]) for x in selected]
    if len(keys)!=len(set(keys)):raise ValueError("duplicate recovery source key")
    OUT.mkdir(parents=True,exist_ok=True)
    write(OUT/"missing-named-items.csv",missing_rows,list(missing_rows[0]))
    write(OUT/"source-candidate-audit.csv",unresolved,["kind","item_id","texture_name","texinfo_hash","texinfo_path","record_index","edge_count","physical_g1t_candidates","source_paths","status"])
    dump(OUT/"decode-plan.json",selected)
    paths=sorted({x[k] for x in selected for k in ("texinfo_path","g1t_path")})
    (OUT/"sparse-paths.txt").write_text("".join("/"+x+"\n" for x in paths),encoding="utf-8")
    summary={"named_items_missing":len(missing),"missing_item_ids_with_exact_label":sum(bool(v) for v in by_id.values()),
      "missing_item_ids_with_decode_ready_source":sum("EXACT_SOURCE_PAIR_READY_FOR_DECODE" in v for v in by_id.values()),
      "unresolved_misc_index_records":sum(x["status"]!="INDEXED_ORIGINAL_TEXINFO_G1T_PAIR" for x in misc),
      "decode_ready_sources":len(selected),"decode_ready_by_kind":dict(Counter(x["category_candidate"] for x in selected)),
      "original_game_id_mapping_verified":False}
    assert summary["missing_item_ids_with_exact_label"]==sum(int(x["exact_native_filename_rows"])>0 for x in missing_rows)
    dump(OUT/"plan-summary.json",summary);print(json.dumps(summary,indent=2))
def review():
    from Scripts.resources.export_native_misc_samples import export
    plan=json.loads((OUT/"decode-plan.json").read_text())
    decoded=[]
    if plan:
        # Use the existing strict TEXINFO/G1T source decoder, no reference image substitution.
        export(plan,OUT/"recovered-native")
        decoded=rows(OUT/"recovered-native/misc_native_sample_manifest.csv")
        assert len(decoded)==len(plan)
    roster=rows(M/"m26_62_third_party_portrait_roster.csv")
    misc=rows(T/"Indexes/native_misc_png_catalog.csv")
    assert len(roster)==62 and len(misc)==3930
    candidates=[];seen=set()
    for row in misc+decoded:
        if not row["png_path"]:continue
        path=Path(row["png_path"])
        if digest(path)!=row["png_sha256"]:raise ValueError("candidate PNG hash mismatch "+str(path))
        # Deduplicate exact image bytes before the runner-up margin.
        if row["png_sha256"] in seen:continue
        seen.add(row["png_sha256"])
        im=thumb(path)
        if im is not None:candidates.append((row,im))
    if not candidates:raise ValueError("no candidate images")
    matrix=np.stack([v for _,v in candidates])
    result=[];summary_rows=[]
    for row in roster:
        pid=row["reference_pokohex_portrait_id"];ref=Path(row["reference_png"])
        q=thumb(ref)
        if q is None:raise ValueError("invalid reference portrait")
        d=np.mean(np.abs(matrix-q),axis=1)/255.0
        order=np.argsort(d,kind="stable")
        best=float(d[order[0]]);gap=float(d[order[1]]-best)
        # Screening only; require human review and independent source identity.
        status="STRONG_VISUAL_REVIEW_CANDIDATE" if best<=.015 and gap>=.015 else "NO_STRONG_MATCH_IN_EXPANDED_SCOPE"
        summary_rows.append({"portrait_reference_id":pid,"reference_name":row["reference_pokohex_english_name"],
          "best_mae":best,"runner_up_gap":gap,"status":status,"native_game_id_verified":False})
        for rank,j in enumerate(order[:5],1):
            c=candidates[int(j)][0]
            result.append({"portrait_reference_id":pid,"rank":rank,"reference_name":row["reference_pokohex_english_name"],
               "texture_name":c["texture_name"],"texinfo_hash":c["texinfo_hash"],"g1t_hash":c["g1t_hash"],
               "record_index":c["record_index"],"native_png_path":c["png_path"],"native_png_sha256":c["png_sha256"],
               "normalized_mae":float(d[j]),"status":status})
    write(OUT/"portrait-expanded-review.csv",summary_rows,list(summary_rows[0]))
    write(OUT/"portrait-top5-candidates.csv",result,list(result[0]))
    summary={**json.loads((OUT/"plan-summary.json").read_text()),"decoded_new_png_candidates":sum(bool(x["png_path"]) for x in decoded),
       "decoded_missing_item_png_candidates":sum(bool(x["png_path"]) and x["category_candidate"]=="missing_named_item_filename_candidate" for x in decoded),
       "decode_failures":sum(not x["png_path"] for x in decoded),
       "expanded_portrait_refs":len(roster),"expanded_distinct_nonempty_png_candidates":len(candidates),
       "strong_visual_review_candidates":sum(x["status"]=="STRONG_VISUAL_REVIEW_CANDIDATE" for x in summary_rows),
       "native_villager_id_verified":False,"coverage":"published misc textures plus uniquely resolved original source pairs; not all possible FDATA payloads"}
    dump(OUT/"summary.json",summary);print(json.dumps(summary,indent=2))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--plan",action="store_true");a=p.parse_args()
    if a.plan:get_plan()
    else:review()
