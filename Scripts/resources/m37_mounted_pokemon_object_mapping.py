#!/usr/bin/env python3
"""M37 — verify mounted Pokémon texture mappings from exact original typed KIDS objects."""
import argparse,csv,hashlib,json,re,struct,subprocess
from collections import Counter,defaultdict
from pathlib import Path
from PIL import Image
from Scripts.resources.m16_verify_pokemon_texture_kidsobjdb import parse_kids
from Scripts.resources.m34_missing_image_recovery import rows,write,dump,R,T

M36=Path("build/m36")
OUT=Path("build/m37")
NATIVE=Path("UnPack/2.0.1/romfs/motor_asset_re/KIDS_PLATFORM_OUNCE")
TYPE=0x79991e79
OWNER=0x9d1afa46
G1T=0xc8bb66da
TEX=0x2276fc56
WRAP=0x2856a1b3
VALUES=0x34cbb458
KEYS=0xe88c8d60
def hx(i):return f"{i:08x}" if i is not None else ""
def sha(b):return hashlib.sha256(b).hexdigest()
def tree():
    result={}
    raw=subprocess.check_output(["git","ls-tree","-r","-z","HEAD","--",NATIVE.as_posix()])
    for v in raw.split(b"\0"):
        if not v:continue
        meta,p=v.split(b"\t",1);mode,kind,blob=meta.decode().split()
        if kind=="blob":result[p.decode()]=blob
    return result
def png_path(r):
    p=Path(r["png_path"])
    if not p.is_relative_to(M36) or ".." in p.parts:raise ValueError("unsafe artifact PNG path")
    return p
def input_rows():
    recovery=rows(M36/"recovered-images.csv")
    assert len(recovery)==492 and len({r["png_sha256"] for r in recovery})==492
    for row in recovery:
        p=png_path(row)
        if sha(p.read_bytes())!=row["png_sha256"]:raise ValueError("M36 PNG hash mismatch")
        with Image.open(p) as im:
            if im.size!=(int(row["crop_width"]),int(row["crop_height"])):raise ValueError("PNG dimensions mismatch")
            im.verify()
    pkm=[r for r in recovery if r["source_kind"]=="pokemon"]
    assert len(pkm)==124 and sum("/MountPoint_2/" in r["original_texinfo_path"] for r in pkm)==122
    assert len({(r["texinfo_hash"],r["g1t_hash"],r["record_index"]) for r in pkm})==124
    return recovery,pkm
def plan():
    OUT.mkdir(parents=True,exist_ok=True)
    _,pkm=input_rows()
    by_pair=defaultdict(list)
    for r in rows(T/"Indexes/layout-textures.tsv","\t"):
        by_pair[r["texinfo_hash"].lower(),r["g1t_hash"].lower()].append(r)
    tracked=tree();db_by_hash=defaultdict(list)
    for path,blob in tracked.items():
        m=re.fullmatch(r"(?:root|system)_\d+_([0-9a-f]{8})\.kidsobjdb",Path(path).name,re.I)
        if m:db_by_hash[m[1].lower()].append({"path":path,"blob":blob})
    sources=[];bindings=[]
    for r in pkm:
        th,gh=r["texinfo_hash"],r["g1t_hash"]
        hits=by_pair[th,gh]
        for edge in hits:
            label=edge["objdb_file"]
            m=re.search(r"(0x[0-9a-f]{8})__([0-9a-f]{8})\.kidsobjdb$",label,re.I)
            candidates=[]
            if m:
                pack,dh=m[1].lower()+".fdata",m[2].lower()
                candidates=[d for d in db_by_hash[dh] if Path(d["path"]).parent.parent.name.lower()==pack]
            # Multiple path aliases with the same Git blob are retained as one byte source,
            # but separate conflicting blobs are never arbitrarily selected.
            by_blob=defaultdict(list)
            for d in candidates:by_blob[d["blob"]].append(d["path"])
            chosen=None
            if len(by_blob)==1:
                blob,paths=next(iter(by_blob.items()))
                chosen={"path":sorted(paths)[0],"blob":blob,"equivalent_paths":sorted(paths)}
                sources.append(chosen)
            bindings.append({"texture_name":r["texture_name"],"texinfo_hash":th,"g1t_hash":gh,
              "record_index":r["record_index"],"original_texinfo_path":r["original_texinfo_path"],
              "png_sha256":r["png_sha256"],"layout_edge":edge,"db":chosen,"candidate_db_paths":candidates})
        if not hits:
            bindings.append({"texture_name":r["texture_name"],"texinfo_hash":th,"g1t_hash":gh,
                "record_index":r["record_index"],"original_texinfo_path":r["original_texinfo_path"],
                "png_sha256":r["png_sha256"],"layout_edge":None,"db":None,"candidate_db_paths":[]})
    unique={x["path"]:x for x in sources}
    (OUT/"sparse-paths.txt").write_text("".join("/"+p+"\n" for p in sorted(unique)),encoding="utf-8")
    dump(OUT/"typed-db-plan.json",{"bindings":bindings,"sources":list(unique.values())})
    summary={"mountpoint2_sprite_rows":122,"mountpoint1_sprite_rows":2,"layout_edge_rows":len(bindings),
       "edges_with_unique_db_blob":sum(bool(x["db"]) for x in bindings),"unique_db_files_planned":len(unique)}
    dump(OUT/"plan-summary.json",summary);print(json.dumps(summary,indent=2))
def scalar(n,k):
    p=n["fields"].get(k)
    return p["u32"] if p and p["kind"]==5 and p["count"]==1 else None
def array(b,n,k):
    p=n["fields"].get(k)
    if not p or p["kind"]!=5 or p["count"]<1:return None
    return struct.unpack_from("<"+"I"*p["count"],b,p["offset"])
def run():
    _,pkm=input_rows()
    plan=json.loads((OUT/"typed-db-plan.json").read_text());dbs={};db_reports=[]
    for d in plan["sources"]:
        p=Path(d["path"])
        try:
            b=p.read_bytes()
            if hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()!=d["blob"]:raise ValueError("Git blob mismatch")
            head,nodes=parse_kids(b)
            reverse=defaultdict(list);owner_refs=defaultdict(list)
            for oid,n in nodes.items():
                if n["type"]==TYPE:
                    target=scalar(n,WRAP)
                    if target:reverse[target].append(oid)
                if n["type"]==OWNER:
                    v=array(b,n,VALUES);k=array(b,n,KEYS)
                    if v is not None:
                        for i,obj in enumerate(v):
                            owner_refs[obj].append({"owner_oid":hx(oid),"slot":i,
                                "raw_key":hx(k[i]) if k is not None and len(v)==len(k) else "",
                                "value_byte_offset":n["fields"][VALUES]["offset"]+4*i,
                                "key_byte_offset":n["fields"][KEYS]["offset"]+4*i if k is not None and len(v)==len(k) else None,
                                "value_count":len(v),"key_count":len(k) if k is not None else 0})
            dbs[d["path"]]=(b,nodes,reverse,owner_refs)
            db_reports.append({"path":d["path"],"status":"ORIGINAL_TYPED_DB_PARSED",**head,
                "static_texture_nodes":sum(n["type"]==TYPE for n in nodes.values()),
                "pack_settings_nodes":sum(n["type"]==OWNER for n in nodes.values())})
        except (OSError,ValueError,KeyError,struct.error) as exc:
            db_reports.append({"path":d["path"],"status":"DB_PARSE_OR_SOURCE_FAILURE","reason":str(exc)})
    results=[];graph=[]
    for binding in plan["bindings"]:
        th=int(binding["texinfo_hash"],16);gh=int(binding["g1t_hash"],16)
        edge=binding["layout_edge"];d=binding["db"];path=d["path"] if d else ""
        entry={"texture_name":binding["texture_name"],"texinfo_hash":hx(th),"g1t_hash":hx(gh),"record_index":binding["record_index"],
          "mountpoint":"MountPoint_2" if "/MountPoint_2/" in binding["original_texinfo_path"] else "MountPoint_1",
          "png_sha256":binding["png_sha256"],"objdb_file":path,
          "layout_object_oid":edge["object_hash"] if edge else "",
          "typed_object_oid":"","typed_object_offset":"","g1t_field_offset":"","texinfo_field_offset":"",
          "wrapper_backrefs":0,"owner_slot_edges":0,"status":"UNRESOLVED_TYPED_DB"}
        if path in dbs and edge:
            b,nodes,reverse,owners=dbs[path];oid=int(edge["object_hash"],16);n=nodes.get(oid)
            if n and n["type"]==TYPE and scalar(n,G1T)==gh and scalar(n,TEX)==th:
                entry.update(typed_object_oid=hx(oid),typed_object_offset=n["offset"],g1t_field_offset=n["fields"][G1T]["offset"],
                     texinfo_field_offset=n["fields"][TEX]["offset"],status="EXACT_TYPED_OBJECT_PAIR")
                srcs=[oid]+sorted(reverse[oid])
                entry["wrapper_backrefs"]=len(reverse[oid])
                for source in srcs:
                    sn=nodes[source]
                    for ref in owners[source]:
                        graph.append({"mountpoint":entry["mountpoint"],"texture_name":entry["texture_name"],
                          "texinfo_hash":hx(th),"g1t_hash":hx(gh),"png_sha256":entry["png_sha256"],
                          "objdb_file":path,"objdb_sha256":sha(b),"texture_object_oid":hx(oid),
                          "source_oid":hx(source),"source_type_hash":hx(sn["type"]),
                          "source_wrap_field_offset":sn["fields"][WRAP]["offset"] if source!=oid else "",
                          "relationship":"DIRECT_TEXTURE_OBJECT" if source==oid else "TYPED_SOURCE_WRAPS_TEXTURE_OBJECT",
                          **ref,"gameplay_identity_verified":False})
                        entry["owner_slot_edges"]+=1
            else:
                # A matching object elsewhere is evidence for review, not a replacement for the indexed object.
                found=[hx(k) for k,v in nodes.items() if v["type"]==TYPE and scalar(v,G1T)==gh and scalar(v,TEX)==th]
                entry["status"]="INDEXED_OID_MISMATCH_OTHER_TYPED_CANDIDATES" if found else "INDEXED_OID_NO_TYPED_PAIR"
                entry["other_candidate_oids"]=";".join(found)
        results.append(entry)
    fields=["texture_name","texinfo_hash","g1t_hash","record_index","mountpoint","png_sha256","objdb_file","layout_object_oid","typed_object_oid","typed_object_offset","g1t_field_offset","texinfo_field_offset","wrapper_backrefs","owner_slot_edges","status","other_candidate_oids"]
    write(OUT/"typed-image-bindings.csv",results,fields)
    gf=["mountpoint","texture_name","texinfo_hash","g1t_hash","png_sha256","objdb_file","objdb_sha256","texture_object_oid","source_oid","source_type_hash","source_wrap_field_offset","relationship","owner_oid","slot","raw_key","value_byte_offset","key_byte_offset","value_count","key_count","gameplay_identity_verified"]
    write(OUT/"typed-owner-slot-graph.csv",graph,gf);dump(OUT/"original-db-parse-report.json",db_reports)
    exact={x["png_sha256"] for x in results if x["status"]=="EXACT_TYPED_OBJECT_PAIR"}
    owned={x["png_sha256"] for x in graph}
    best=[x for x in rows(M36/"portrait-recovered-review.csv") if x["rank"]=="1" and x["review_candidate"]=="1"]
    assert len(best)==62 and len({x["png_sha256"] for x in best})==62 and {int(x["portrait_reference_id"]) for x in best}==set(range(317,379))
    by_sha={x["png_sha256"]:x for x in pkm}
    portraits=[]
    for x in best:
        r=by_sha[x["png_sha256"]]
        portraits.append({"portrait_reference_id":x["portrait_reference_id"],"texture_name":x["texture_name"],"png_sha256":x["png_sha256"],
         "original_texinfo_path":r["original_texinfo_path"],"mae":x["mae"],"best_gap":x["best_gap"],
         "typed_texture_pair_verified":int(x["png_sha256"] in exact),"typed_owner_slot_verified":int(x["png_sha256"] in owned),
         "gameplay_id_verified":0})
    write(OUT/"recovered-62-portrait-evidence.csv",portraits,list(portraits[0]))
    s={**json.loads((OUT/"plan-summary.json").read_text()),"db_parse_status":dict(Counter(x["status"] for x in db_reports)),
      "binding_status":dict(Counter(x["status"] for x in results)),"exact_typed_pngs":len(exact),
      "mountpoint2_exact_typed_pngs":len({x["png_sha256"] for x in results if x["mountpoint"]=="MountPoint_2" and x["status"]=="EXACT_TYPED_OBJECT_PAIR"}),
      "pngs_with_owner_slot_edges":len(owned),"owner_slot_edge_rows":len(graph),
      "portrait_visual_candidates":62,"portrait_candidates_with_typed_pair":sum(x["typed_texture_pair_verified"] for x in portraits),
      "portrait_candidates_with_owner_slot":sum(x["typed_owner_slot_verified"] for x in portraits),"runtime_gameplay_ids_verified":0}
    dump(OUT/"summary.json",s);print(json.dumps(s,indent=2))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--plan",action="store_true");a=p.parse_args()
    if a.plan:plan()
    else:run()
