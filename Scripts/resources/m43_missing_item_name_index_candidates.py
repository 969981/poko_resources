#!/usr/bin/env python3
"""M43.1: exact name-index candidates, original row audit, and missing texture source inventory.
No candidate is a verified item image mapping. No filename or translated string similarity promotion.
"""
import csv,hashlib,json,struct
from collections import Counter,defaultdict
from pathlib import Path
from Scripts.resources.m34_missing_image_recovery import rows,write,dump
from Scripts.resources.analyze_native_item_fields import EXPECTED_SHA256,HEADER_SIZE,STRIDE,ROW_COUNT
OUT=Path("build/m43")
I=Path("UnPack/2.0.1/Resources/Items/Native_2.0.1")
SOURCE=Path("UnPack/2.0.1/romfs/LD_C0_R.BIN/decoded/00983.bin")
LANG=("jp","en","fr","it","de","es","zht","ko","zhs")
def run():
    OUT.mkdir(parents=True,exist_ok=True)
    raw=SOURCE.read_bytes();assert hashlib.sha256(raw).hexdigest()==EXPECTED_SHA256
    assert len(raw)==HEADER_SIZE+ROW_COUNT*STRIDE and struct.unpack_from("<II",raw)==(4600,3)
    names={int(x["item_id"]):x for x in rows(I/"native_item_catalog.csv")}
    fields={int(x["item_id"]):x for x in rows(I/"native_item_raw_fields.csv")}
    icons={int(x["item_id"]):x for x in rows(I/"native_icon_complete_catalog.csv")}
    assert set(names)==set(fields)==set(range(4600)) and len(icons)==1615
    record={i:raw[HEADER_SIZE+i*STRIDE:HEADER_SIZE+(i+1)*STRIDE] for i in names}
    index={i:struct.unpack_from("<H",b,0x22)[0] for i,b in record.items()}
    for i,b in record.items():
        assert b.hex()==fields[i]["raw_record_hex"] and index[i]==int(names[i]["native_name_index"])
    named={i for i,x in names.items() if x["zhs"] not in ("","(Empty)")}
    missing=named-set(icons);assert len(named)==3585 and len(missing)==2040
    by_idx=defaultdict(list)
    for i in sorted(named&icons.keys()):by_idx[index[i]].append(i)
    candidates=[];inventory=[];pairs=[]
    for i in sorted(missing):
        c=by_idx[index[i]];b=record[i];g=b[0x26]
        n=names[i]
        base={"item_id":i,"name_index":index[i],"name_index_offset":hex(HEADER_SIZE+i*STRIDE+0x22),
            "name_zhs":n["zhs"],"name_en":n["en"],"raw_0x26":g,"raw_0x39":b[0x39],"raw_0x3a":b[0x3a],
            "source_record_sha256":hashlib.sha256(b).hexdigest()}
        ok=len(c)==1 and all(n[k]==names[c[0]][k] for k in LANG)
        inventory.append({**base,"candidate_count":len(c),"candidate_ids":";".join(map(str,c)),
            "status":"UNIQUE_SAME_NATIVE_NAME_INDEX_CANDIDATE" if ok else "NO_UNIQUE_SAME_INDEX_CANDIDATE",
            "native_icon_selector_verified":0})
        if not ok:continue
        j=c[0];d=record[j];im=icons[j]
        png=im["native_png"];assert png and im["native_png_sha256"]
        candidates.append({**base,"candidate_item_id":j,"candidate_raw_0x26":d[0x26],
            "candidate_raw_0x39":d[0x39],"candidate_raw_0x3a":d[0x3a],
            "candidate_name_index":index[j],"candidate_record_sha256":hashlib.sha256(d).hexdigest(),
            "candidate_native_png":png,"candidate_png_sha256":im["native_png_sha256"],
            "candidate_g1t_hash":im["source_g1t_hash"],"candidate_texinfo_hash":im["source_texinfo_hash"],
            "all_nine_names_equal":1,"raw_records_identical":int(b==d),
            "same_byte_offsets":",".join(f"{o:02x}" for o in range(STRIDE) if b[o]==d[o]),
            "evidence_grade":"NATIVE_NAME_INDEX_EQUAL_NOT_ICON_SELECTOR",
            "native_icon_selector_verified":0})
        pairs.append((i,b,j,d))
    assert len(candidates)==901 and sum(x["raw_0x26"]==18 for x in candidates)==875
    write(OUT/"missing-item-inventory.csv",inventory,list(inventory[0]))
    write(OUT/"same-name-index-candidates.csv",candidates,list(candidates[0]))
    # Hypothesis check: does any literal unaligned u16/u32 in the missing row contain the candidate item ID?
    # A coincidental isolated hit is not a selector. Preserve all offsets incl. zero hits.
    sweep=[]
    for w in (2,4):
        for o in range(STRIDE-w+1):
            hits=[(i,j) for i,b,j,d in pairs if int.from_bytes(b[o:o+w],"little")==j]
            sweep.append({"offset":f"0x{o:02x}","width":w,"candidate_id_literal_matches":len(hits),
                "pairs_tested":len(pairs),"examples":";".join(f"{i}->{j}" for i,j in hits[:8]),
                "group18_matches":sum(record[i][0x26]==18 for i,j in hits),"semantic_verified":0})
    write(OUT/"candidate-id-literal-offset-audit.csv",sweep,list(sweep[0]))
    groups=Counter((x["raw_0x26"],x["candidate_raw_0x26"]) for x in candidates)
    write(OUT/"raw-group-pair-counts.csv",[{"missing_raw_group":g,"candidate_raw_group":h,"pairs":n} for (g,h),n in sorted(groups.items())],["missing_raw_group","candidate_raw_group","pairs"])
    # Remaining typed RDB payload gaps are the next decode search universe.
    inv=rows(Path("build/m35")/"rdb-resource-inventory.csv")
    gaps=[x for x in inv if not x["selected_path"]]
    assert len(gaps)==569
    write(OUT/"missing-typed-image-payloads.csv",gaps,list(gaps[0]))
    gap_groups=Counter((x["fdata"],x["type"],x["platform_flags"],x["status"]) for x in gaps)
    write(OUT/"missing-payload-container-counts.csv",[{"archive":p,"type":t,"platform_flags":f,"status":s,"rows":n} for (p,t,f,s),n in sorted(gap_groups.items())],["archive","type","platform_flags","status","rows"])
    report={"item_rows":4600,"named_items":3585,"direct_image_linked_named_items":1545,
        "missing_named_items":2040,"same_native_name_index_unique_candidates":901,
        "remaining_without_unique_name_index_candidate":1139,"raw_group18_missing":sum(record[i][0x26]==18 for i in missing),
        "raw_group18_candidates":875,"maximum_literal_candidate_id_hits_at_any_offset":max(x["candidate_id_literal_matches"] for x in sweep),
        "typed_image_payload_gaps":569,"new_verified_item_image_bindings":0,
        "native_icon_selector_verified":False,"source_item_table_sha256":EXPECTED_SHA256}
    dump(OUT/"summary.json",report);print(json.dumps(report,indent=2))
if __name__=="__main__":run()
