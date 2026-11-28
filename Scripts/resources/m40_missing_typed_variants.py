#!/usr/bin/env python3
"""M40: recover unresolved original typed KIDSOBJDB aliases and group native variants."""
import argparse,hashlib,json,re
from collections import Counter,defaultdict
from pathlib import Path
from Scripts.resources.m34_missing_image_recovery import rows,write,dump,T
from Scripts.resources.m36_recover_decoded_atlases import materialize
from Scripts.resources.m37_mounted_pokemon_object_mapping import tree,scalar,TYPE,G1T,TEX
from Scripts.resources.m16_verify_pokemon_texture_kidsobjdb import parse_kids
from Scripts.resources.g1t_to_png import parse_texinfo
from Scripts.unpack.core import parse_rdb,parse_rdx
from Scripts.resources.m35_rdb_image_payload_inventory import ROOT,NATIVE
from Scripts.resources.export_native_misc_samples import export
OUT=Path("build/m40")
M39=Path("build/m39-accepted")
M35=Path("build/m35")
def plan():
    OUT.mkdir(parents=True,exist_ok=True)
    inventory=defaultdict(list)
    for x in rows(M35/"rdb-resource-inventory.csv"):
        inventory[x["type"],x["name_hash"]].append(x)
    edges=defaultdict(list)
    for x in rows(T/"Indexes/layout-textures.tsv","\t"):
        if x["g1t_hash"]!="00000000":edges[x["texinfo_hash"],x["g1t_hash"]].append(x)
    # Index exact original RDB records, including decoded aliases whose extension is not kidsobjdb.
    original=defaultdict(list)
    for catalog in ("root","system"):
        rdx=parse_rdx((ROOT/(catalog+".rdx")).read_bytes())
        records,_=parse_rdb((ROOT/(catalog+".rdb")).read_bytes(),catalog,rdx)
        for x in records:
            if x.type_hash!=0x20a6a0bb:continue
            container=rdx[x.fdata_index] if 0<=x.fdata_index<len(rdx) else None
            pack=container.filename if container else "data"
            original[catalog,x.record_index,f"{x.name_hash:08x}",pack].append(x)
    dbfiles=defaultdict(list);db_audit=[]
    for p,b in tree().items():
        path=Path(p)
        m=re.fullmatch(r"(root|system)_(\d+)_([0-9a-f]{8})\.(kidsobjdb|fdata_idrk\.bin|bin)",path.name)
        if not m or path.parent.name not in ("native","decoded"):continue
        pack=path.parent.parent.name
        key=(m[1],int(m[2]),m[3],pack)
        matches=original.get(key,[])
        if len(matches)!=1:continue
        x=matches[0]
        dbfiles[pack,m[3]].append((p,b,x.uncompressed_size))
        db_audit.append({"path":p,"blob":b,"catalog":m[1],"record_index":int(m[2]),"hash":m[3],
           "pack":pack,"original_rdb_offset":x.rdb_offset,"original_size":x.uncompressed_size,"extension":m[4]})
    if not db_audit:raise ValueError("no exact original typed RDB KIDSOBJDB records")
    write(OUT/"typed-db-inventory.csv",db_audit,list(db_audit[0]))
    misc=[x for x in rows(M35/"unresolved-misc-rdb-candidates.csv") if int(x["layout_distinct_g1t_hashes"])>1]
    assert len(misc)==426 and len({(x["texinfo_hash"],x["record_index"]) for x in misc})==50
    accepted=rows(M39/"variant-plan-audit.csv")
    prior={(x["texinfo_hash"],x["record_index"],x["g1t_hash"]) for x in accepted if x["plan_status"]=="READY"}
    assert len(prior)==330
    misc=[x for x in misc if (x["texinfo_hash"],x["record_index"],x["g1t_hash"]) not in prior]
    assert len(misc)==96
    ready=[];audit=[];paths=set()
    for x in misc:
        th,gh=x["texinfo_hash"],x["g1t_hash"]
        ts,gs=inventory["texinfo",th],inventory["g1t",gh]
        bound=[]
        for edge in edges[th,gh]:
            m=re.search(r"(0x[0-9a-f]{8})__([0-9a-f]{8})\.kidsobjdb$",edge["objdb_file"])
            if not m:continue
            byblob=defaultdict(list)
            for p,b,size in dbfiles[m[1]+".fdata",m[2]]:byblob[b].append((p,size))
            if len(byblob)==1:
                b,ps=next(iter(byblob.items()))
                path,size=sorted(ps,key=lambda v:(not v[0].endswith(".kidsobjdb"),v[0]))[0]
                bound.append({"path":path,"blob":b,"oid":edge["object_hash"],"original_size":size})
        if len(ts)==len(gs)==1 and ts[0]["selected_path"] and gs[0]["selected_path"] and bound:
            ready.append({"sprite":x,"texinfo":ts[0],"g1t":gs[0],"objects":bound})
            paths.update([ts[0]["selected_path"],gs[0]["selected_path"]]+[z["path"] for z in bound])
            status="READY"
        else:status="UNRESOLVED_SOURCE"
        audit.append({**x,"typed_db_candidates":len(bound),"plan_status":status})
    dump(OUT/"plan.json",ready)
    write(OUT/"variant-plan-audit.csv",audit,list(audit[0]))
    (OUT/"sparse-paths.txt").write_text("".join("/"+p+"\n" for p in sorted(paths)))
    print(json.dumps({"input_sprite_records":50,"texinfo_hashes":40,"remaining_pairs":96,"ready":len(ready),"paths":len(paths)}))
def run():
    plan=json.loads((OUT/"plan.json").read_text())
    dbs={}; failures=[]; ready=[]; provenance={}; staged={}; tinfos={}
    for p in plan:
        x=p["sprite"];th,gh=x["texinfo_hash"],x["g1t_hash"];key=(th,gh,x["record_index"])
        matches=[]
        for o in p["objects"]:
            try:
                path=o["path"]
                if path not in dbs:
                    data=Path(path).read_bytes()
                    if len(data)!=o["original_size"]:raise ValueError("original RDB size mismatch")
                    if hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()!=o["blob"]:raise ValueError("DB blob mismatch")
                    head,nodes=parse_kids(data);dbs[path]=(head,nodes)
                head,nodes=dbs[path];n=nodes.get(int(o["oid"],16))
                if n and n["type"]==TYPE and scalar(n,G1T)==int(gh,16) and scalar(n,TEX)==int(th,16):
                    matches.append({**o,"db_sha256":head["source_sha256"],"node_offset":n["offset"],
                       "g1t_field_offset":n["fields"][G1T]["offset"],"texinfo_field_offset":n["fields"][TEX]["offset"]})
            except (OSError,ValueError,KeyError) as e:
                failures.append({"texinfo_hash":th,"g1t_hash":gh,"record_index":x["record_index"],"reason":str(e),"stage":"typed_db"})
        if not matches:
            failures.append({"texinfo_hash":th,"g1t_hash":gh,"record_index":x["record_index"],"reason":"No exact typed object pair","stage":"pair"})
            continue
        try:
            sources=[]
            for kind in ("texinfo","g1t"):
                q=p[kind];path=q["selected_path"]
                if path not in staged:staged[path]=materialize(q)
                sources.append(staged[path])
            (tp,ts),(gp,gs)=sources
            if str(tp) not in tinfos:tinfos[str(tp)]=parse_texinfo(tp.read_bytes())
            rec=tinfos[str(tp)][int(x["record_index"])]
            if rec["name"]!=x["texture_name"] or rec["uv_status"]!="RECT_OK":raise ValueError("TEXINFO label/UV mismatch")
            if key in provenance:raise ValueError("duplicate pair")
            provenance[key]={"typed_objects_json":json.dumps(matches,sort_keys=True),"original_texinfo_path":p["texinfo"]["selected_path"],
              "original_g1t_path":p["g1t"]["selected_path"],"original_texinfo_sha256":ts,"original_g1t_sha256":gs,
              "locale":"UNKNOWN","variant_identity":"NATIVE_TYPED_PAIR_NOT_VERIFIED_LANGUAGE"}
            ready.append({"texture_name":rec["name"],"category_candidate":"multi_g1t_native_variant",
                "texinfo_hash":th,"g1t_hash":gh,"texinfo_path":str(tp),"g1t_path":str(gp),"record_index":str(rec["record_index"]),
                "layer":str(rec["texture_layer_raw_u32"]),**{f"uv_{k}":str(rec[k]) for k in ("u0","v0","u1","v1")}})
        except (OSError,ValueError,KeyError,IndexError) as e:
            failures.append({"texinfo_hash":th,"g1t_hash":gh,"record_index":x["record_index"],"reason":str(e),"stage":"source"})
    decoded=[]
    for i in range(0,len(ready),60):
        target=OUT/"decoded"/f"batch_{i//60:02d}"
        export(ready[i:i+60],target)
        for row in rows(target/"misc_native_sample_manifest.csv"):
            k=(row["texinfo_hash"],row["g1t_hash"],row["record_index"])
            decoded.append({**row,**provenance[k]})
    good=[x for x in decoded if x["png_path"]]
    if decoded:write(OUT/"native-variants.csv",decoded,list(decoded[0]))
    write(OUT/"failures.csv",failures,["texinfo_hash","g1t_hash","record_index","reason","stage"])
    groups=Counter((x["texinfo_hash"],x["record_index"]) for x in good)
    report={"input_sprite_records":50,"candidate_pairs":96,"planned":len(plan),"exact_typed_pairs_ready":len(ready),
        "decoded_png_candidates":len(good),"distinct_png_contents":len({x["png_sha256"] for x in good}),
        "sprite_records_with_any_variant":len(groups),"variants_per_sprite":dict(Counter(groups.values())),
        "failed_validation_events":len(failures),"decode_failure_rows":len(decoded)-len(good),
        "native_locale_bindings_verified":0,"gameplay_identity_verified":False}
    # Group accepted M39 plus M40 by exact original object DB. Multiple DBs can share a PNG.
    prior=rows(M39/"native-variants.csv")
    assert len(prior)==330
    all_rows=prior+good
    keys={(x["texinfo_hash"],x["record_index"],x["g1t_hash"]) for x in all_rows}
    assert len(keys)==len(all_rows)
    groups=defaultdict(list)
    group_rows=[]
    for x in all_rows:
        for o in json.loads(x["typed_objects_json"]):
            dbkey=(o["path"],o["db_sha256"])
            groups[dbkey].append(x)
            group_rows.append({"db_path":o["path"],"db_sha256":o["db_sha256"],"object_oid":o["oid"],
                "texture_name":x["texture_name"],"texinfo_hash":x["texinfo_hash"],"record_index":x["record_index"],
                "g1t_hash":x["g1t_hash"],"png_sha256":x["png_sha256"],"native_locale":"UNKNOWN"})
    write(OUT/"variant-db-groups.csv",group_rows,list(group_rows[0]))
    group_report=[{"db_path":p,"db_sha256":h,"sprite_pairs":len(v),
        "distinct_sprites":len({(x["texinfo_hash"],x["record_index"]) for x in v}),
        "native_locale":"UNKNOWN"} for (p,h),v in sorted(groups.items())]
    dump(OUT/"variant-db-group-summary.json",group_report)
    report.update({"cumulative_variants":len(all_rows),"cumulative_distinct_contents":len({x["png_sha256"] for x in all_rows}),
        "remaining_unresolved_pairs":426-len(all_rows),"native_db_groups":len(groups)})
    dump(OUT/"summary.json",report);print(json.dumps(report,indent=2))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--plan",action="store_true");a=p.parse_args()
    if a.plan:plan()
    else:run()
