#!/usr/bin/env python3
"""M35: RDB/RDX typed resource inventory, exact record-key decoded-payload recovery."""
import argparse,csv,hashlib,json,re,subprocess
from collections import Counter,defaultdict
from pathlib import Path
from Scripts.unpack.core import parse_rdb,parse_rdx
from Scripts.resources.g1t_to_png import parse_texinfo
from Scripts.resources.m34_missing_image_recovery import rows,write,dump,item_id,R,T,I

ROOT=Path("2.0.1/romfs/motor_asset_re/KIDS_PLATFORM_OUNCE")
NATIVE=Path("UnPack/2.0.1/romfs/motor_asset_re/KIDS_PLATFORM_OUNCE")
OUT=Path("build/m35")
TYPES={0xF20DE437:"texinfo",0xAFBEC60C:"g1t"}
RECORD=re.compile(r"^(root|system)_(\d+)_(\w{8})\.(texinfo|g1t|fdata_idrk\.bin|bin)$")
def tree_blobs(prefix):
    out={}
    b=subprocess.check_output(["git","ls-tree","-r","-z","HEAD","--",prefix.as_posix()])
    for item in b.split(b"\0"):
        if not item:continue
        meta,p=item.split(b"\t",1);mode,kind,sha=meta.decode().split()
        if kind=="blob":out[p.decode("utf-8")]=sha
    return out
def plan():
    OUT.mkdir(parents=True,exist_ok=True)
    decoded=tree_blobs(NATIVE); original=tree_blobs(ROOT)
    by_key=defaultdict(list)
    for p,sha in decoded.items():
        m=RECORD.fullmatch(Path(p).name)
        if not m:continue
        key=(m[1],int(m[2]),m[3].lower())
        if Path(p).parent.name in ("native","decoded"):
            by_key[key].append((p,sha,m[4]))
    originals=defaultdict(list)
    for p in original:
        n=Path(p).name
        if n.endswith(".fdata"):originals[n].append(p)
        elif re.search(r"\.fdata\.7z\.\d+$",n):
            originals[n.split(".7z.")[0]].append(p)
    records=[]
    for catalog in ("root","system"):
        rdx=parse_rdx((ROOT/(catalog+".rdx")).read_bytes())
        rr,_=parse_rdb((ROOT/(catalog+".rdb")).read_bytes(),catalog,rdx)
        for x in rr:
            if x.type_hash not in TYPES:continue
            ext=TYPES[x.type_hash];key=(catalog,x.record_index,f"{x.name_hash:08x}")
            container=rdx[x.fdata_index] if 0<=x.fdata_index<len(rdx) else None
            container_name=container.filename if container else "data"
            # Exact catalog, record index, name hash, and archive membership.
            candidates=[(p,s,e) for p,s,e in by_key[key] if Path(p).parent.parent.name==container_name and e in (ext,"fdata_idrk.bin","bin")]
            hashes={s for _,s,_ in candidates}
            native=[p for p,s,e in candidates if e==ext and Path(p).parent.name=="native"]
            fallback=[p for p,s,e in candidates if e in ("fdata_idrk.bin","bin") and Path(p).parent.name=="decoded"]
            chosen=""
            if len(hashes)>1:status="CONFLICTING_RECORD_BLOBS"
            elif len(native)==1:chosen=native[0];status="NATIVE_ALIAS_PRESENT"
            elif not native and len(fallback)==1:chosen=fallback[0];status="DECODED_PAYLOAD_WITHOUT_NATIVE_ALIAS"
            elif candidates:status="MULTIPLE_PATHS_REVIEW"
            elif container and originals[container_name]:status="ORIGINAL_ARCHIVE_TRACKED_PAYLOAD_NOT_FOUND"
            else:status="PAYLOAD_NOT_FOUND_IN_SCANNED_TREE"
            records.append({"catalog":catalog,"record_index":x.record_index,"type":ext,"name_hash":key[2],
              "rdb_offset":x.rdb_offset,"unpacked_bytes":x.uncompressed_size,"fdata":container_name,
              "fdata_offset":x.fdata_offset,"fdata_entry_size":x.fdata_entry_size,
              "platform_flags":f"{container.platform_flags:04x}" if container else "",
              "original_archive_paths":";".join(sorted(originals.get(container_name,[]))),
              "candidate_paths":";".join(p for p,_,_ in candidates),"status":status,
              "selected_path":chosen,"git_blob_sha":decoded.get(chosen,"")})
    if not records:raise ValueError("no typed original resource records")
    write(OUT/"rdb-resource-inventory.csv",records,list(records[0]))
    existing=rows(T/"texinfo_names.csv")
    indexed={x["texinfo_path"].removeprefix("./") for x in existing if x["texture_name"]}
    # Reparse only TEXINFO sources absent from the previous name index. Avoid downloading G1T blobs.
    selected=[x for x in records if x["type"]=="texinfo" and x["selected_path"] and x["selected_path"] not in indexed and 4<x["unpacked_bytes"]<=8*1024*1024]
    paths=sorted({x["selected_path"] for x in selected})
    (OUT/"sparse-paths.txt").write_text("".join("/"+p+"\n" for p in paths),encoding="utf-8")
    dump(OUT/"texinfo-plan.json",selected)
    # Audit M34 unresolved G1T from original layout edges without selecting ambiguous resources.
    misc=rows(T/"Indexes/native_misc_texture_index.csv");layout=rows(T/"Indexes/layout-textures.tsv","\t")
    edges=defaultdict(set)
    for x in layout:
        if x["g1t_hash"]!="00000000":edges[x["texinfo_hash"].lower()].add(x["g1t_hash"].lower())
    inventory=defaultdict(list)
    for x in records:
        if x["type"]=="g1t":inventory[x["name_hash"]].append(x)
    result=[]
    for row in misc:
        if row["status"]=="INDEXED_ORIGINAL_TEXINFO_G1T_PAIR":continue
        hashes=sorted(edges[row["texinfo_hash"]])
        for h in hashes or [""]:
            found=inventory[h]
            for x in found or [None]:
                result.append({"texture_name":row["texture_name"],"texinfo_hash":row["texinfo_hash"],"record_index":row["record_index"],"g1t_hash":h,"layout_distinct_g1t_hashes":len(hashes),"typed_rdb_records":len(found),
                    "g1t_catalog":x["catalog"] if x else "","g1t_record_index":x["record_index"] if x else "",
                    "g1t_fdata":x["fdata"] if x else "","g1t_selected_path":x["selected_path"] if x else "",
                    "status":x["status"] if x else "NO_TYPED_RDB_MATCH"})
    write(OUT/"unresolved-misc-rdb-candidates.csv",result,list(result[0]))
    summary={"typed_rdb_records":len(records),"typed_status_counts":dict(Counter(x["type"]+":"+x["status"] for x in records)),
      "unindexed_texinfo_payloads_planned":len(selected),"unindexed_texinfo_paths":len(paths),
      "unresolved_misc_source_records":418,"unresolved_misc_rdb_candidate_rows":len(result),
      "runtime_game_id_verified":False}
    dump(OUT/"plan-summary.json",summary);print(json.dumps(summary,indent=2))
def scan():
    selected=json.loads((OUT/"texinfo-plan.json").read_text())
    have={int(x["item_id"]) for x in rows(I/"native_icon_complete_catalog.csv")}
    missing={int(x["item_id"]) for x in rows(I/"native_item_catalog.csv") if x["zhs"] not in ("","(Empty)") and int(x["item_id"]) not in have}
    assert len(missing)==2040
    output=[];failures=[]
    for x in selected:
        path=Path(x["selected_path"])
        try:
            data=path.read_bytes()
            if len(data)!=x["unpacked_bytes"]:raise ValueError("RDB declared size mismatch")
            raw_sha=hashlib.sha256(data).hexdigest()
            for rec in parse_texinfo(data):
                iid=item_id(rec["name"]);label=rec["name"]
                output.append({"catalog":x["catalog"],"rdb_record_index":x["record_index"],
                    "texinfo_hash":x["name_hash"],"source_path":path.as_posix(),"sha256":raw_sha,
                    "sprite_record_index":rec["record_index"],"texture_name":label,"uv_status":rec["uv_status"],
                    "layer":rec["texture_layer_raw_u32"],"missing_named_item_id":iid if iid in missing else "",
                    "pokemon_label_candidate":int(label.startswith("icon_poke_"))})
        except (OSError,ValueError,KeyError,IndexError) as e:
            failures.append({"catalog":x["catalog"],"record_index":x["record_index"],"path":str(path),"reason":str(e)})
    fields=["catalog","rdb_record_index","texinfo_hash","source_path","sha256","sprite_record_index","texture_name","uv_status","layer","missing_named_item_id","pokemon_label_candidate"]
    write(OUT/"unindexed-texinfo-sprites.csv",output,fields)
    write(OUT/"new-missing-item-labels.csv",[x for x in output if x["missing_named_item_id"]!=""],fields)
    write(OUT/"texinfo-parse-failures.csv",failures,["catalog","record_index","path","reason"])
    summary={**json.loads((OUT/"plan-summary.json").read_text()),
      "texinfo_payloads_parsed":len(selected)-len(failures),"texinfo_parse_failures":len(failures),
      "new_sprite_records":len(output),"missing_item_ids_with_new_filename_candidates":len({x["missing_named_item_id"] for x in output if x["missing_named_item_id"]!=""}),
      "pokemon_label_candidate_rows":sum(x["pokemon_label_candidate"] for x in output),
      "new_png_decoded":0,"gameplay_mapping_verified":False}
    dump(OUT/"summary.json",summary);print(json.dumps(summary,indent=2))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--plan",action="store_true");a=p.parse_args()
    if a.plan:plan()
    else:scan()
