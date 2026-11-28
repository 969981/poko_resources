#!/usr/bin/env python3
"""M43.2: group18 resource-key hypotheses and bounded original ARM64 consumer audit.
The matching key at +0x1a is NOT a proven model/icon selector.
"""
import argparse,csv,hashlib,json,re,struct
from collections import Counter,defaultdict
from pathlib import Path
from Scripts.resources.m34_missing_image_recovery import rows,write,dump
from Scripts.resources.trace_native_species_item_callers import get_sections
from Scripts.resources.m13_native_asset_symbol_xrefs import scan_xrefs
from Scripts.resources.m20_native_species_item_targets import branch_target,arm64_window,SHA_MAIN,SHA_ITEM
from Scripts.resources.analyze_native_item_fields import HEADER_SIZE,STRIDE,ROW_COUNT
OUT=Path("build/m43-selector")
MAIN=Path("2.0.1/exefs/main")
ITEM=Path("UnPack/2.0.1/romfs/LD_C0_R.BIN/decoded/00983.bin")
I=Path("UnPack/2.0.1/Resources/Items/Native_2.0.1")
M43=Path("build/m43-accepted")
def sha(b):return hashlib.sha256(b).hexdigest()
def raw_record_audit():
    b=ITEM.read_bytes();assert sha(b)==SHA_ITEM and len(b)==HEADER_SIZE+ROW_COUNT*STRIDE
    rec={i:b[HEADER_SIZE+i*STRIDE:HEADER_SIZE+(i+1)*STRIDE] for i in range(ROW_COUNT)}
    u16=lambda i,o:int.from_bytes(rec[i][o:o+2],"little")
    candidates=rows(M43/"same-name-index-candidates.csv")
    group=[x for x in candidates if int(x["raw_0x26"])==18]
    assert len(group)==875
    by_key=defaultdict(list)
    icons={int(x["item_id"]):x for x in rows(I/"native_icon_complete_catalog.csv")}
    names={int(x["item_id"]):x for x in rows(I/"native_item_catalog.csv")}
    for j in icons:
        if u16(j,0x1a):by_key[u16(j,0x1a)].append(j)
    key_rows=[];controls=[];pairs=[]
    for x in group:
        i,j=int(x["item_id"]),int(x["candidate_item_id"])
        assert sha(rec[i])==x["source_record_sha256"] and sha(rec[j])==x["candidate_record_sha256"]
        assert rec[i][0x26]==18 and rec[i][0x3a]==15 and u16(i,0x22)==u16(j,0x22)
        k=u16(i,0x1a);matches=sorted(by_key[k])
        key_rows.append({"item_id":i,"name_index_candidate":j,"name_index":u16(i,0x22),
           "source_key_0x1a":k,"candidate_key_0x1a":u16(j,0x1a),
           "nonzero_equal":int(k!=0 and k==u16(j,0x1a)),
           "all_mapped_key_matches":";".join(map(str,matches)),"mapped_key_match_count":len(matches),
           "candidate_in_key_matches":int(j in matches),"key_only_unique_same_target":int(matches==[j]),
           "selector_verified":0})
        pairs.append((i,j))
    assert sum(x["nonzero_equal"] for x in key_rows)==772
    write(OUT/"group18-key-dossier.csv",key_rows,list(key_rows[0]))
    # Distinguish true discrimination from zero padding and arbitrary overlapping windows.
    sweeps=[]
    for w in (2,4):
        for off in range(STRIDE-w+1):
            a=[int.from_bytes(rec[i][off:off+w],"little") for i,j in pairs]
            c=[int.from_bytes(rec[j][off:off+w],"little") for i,j in pairs]
            sweeps.append({"offset":f"0x{off:02x}","width":w,"nonzero_equal":sum(x==y and x!=0 for x,y in zip(a,c)),
                "source_nonzero_unique":len(set(a)-{0}),"target_nonzero_unique":len(set(c)-{0}),
                "zero_equal":sum(x==y==0 for x,y in zip(a,c)),"semantic_verified":0})
    write(OUT/"same-offset-key-sweep.csv",sweeps,list(sweeps[0]))
    # All 49 unmatched named group18 records are negative controls; never assign by key alone.
    missing=rows(M43/"missing-item-inventory.csv")
    for x in missing:
        i=int(x["item_id"])
        if int(x["raw_0x26"])!=18 or x["status"]=="UNIQUE_SAME_NATIVE_NAME_INDEX_CANDIDATE":continue
        k=u16(i,0x1a);matches=sorted(by_key[k])
        controls.append({"item_id":i,"name_zhs":names[i]["zhs"],"key_0x1a":k,
          "mapped_key_matches":";".join(map(str,matches)),"mapped_key_match_count":len(matches),
          "same_name_index_key_matches":";".join(str(j) for j in matches if u16(i,0x22)==u16(j,0x22)),
          "selector_verified":0})
    assert len(controls)==49
    write(OUT/"group18-unmatched-key-controls.csv",controls,list(controls[0]))
    return {"group18_candidates":875,"distinct_candidate_items":len({j for i,j in pairs}),"nonzero_key_0x1a_equal":772,
       "unique_key_only_same_candidate":sum(x["key_only_unique_same_target"] for x in key_rows),
       "candidate_key_collisions":sum(x["candidate_in_key_matches"] and x["mapped_key_match_count"]>1 for x in key_rows),
       "unmatched_controls":49,"unmatched_with_any_key_match":sum(x["mapped_key_match_count"]>0 for x in controls),
       "candidate_target_raw_groups":dict(Counter(str(rec[j][0x26]) for i,j in pairs)),
       "new_verified_item_image_bindings":0}
def code_audit():
    from capstone import Cs,CS_ARCH_ARM64,CS_MODE_ARM,CS_GRP_CALL,CS_GRP_JUMP,CS_GRP_RET
    from capstone.arm64 import ARM64_OP_MEM,ARM64_OP_REG,ARM64_OP_IMM
    raw=MAIN.read_bytes();assert sha(raw)==SHA_MAIN
    fmt,parts=get_sections(raw);assert fmt=="NSO0"
    t=next(x for x in parts if x["name"]=="text")
    code,base=t["data"],t["mem_offset"]
    ro=next(x for x in parts if x["name"]=="rodata")
    md=Cs(CS_ARCH_ARM64,CS_MODE_ARM);md.detail=True
    # Only literal addresses and bounded windows, not guesses that a UI label is a formatter.
    symbols=[]
    for m in re.finditer(rb"[\x20-\x7e]{4,220}\x00",ro["data"]):
        s=m.group()[:-1].decode("ascii")
        if re.search(r"item_(?:%|\\{|[0-9])|(?:item|Item).{0,50}(?:icon|Icon|texture|Texture)|(?:icon|Icon|texture|Texture).{0,50}(?:item|Item)",s):
            symbols.append({"rva":ro["mem_offset"]+m.start(),"text":s,"category":"ITEM_ICON_LITERAL_CANDIDATE"})
    refs=scan_xrefs(code,base,symbols)
    if symbols:write(OUT/"item-icon-literals.csv",symbols,list(symbols[0]))
    if refs:write(OUT/"item-icon-literal-xrefs.csv",refs,list(refs[0]))
    contexts=[]
    for x in refs:
        contexts.append({"kind":"literal_xref","pc":hex(x["pc"]),"literal":x["text"],"window":arm64_window(code,base,x["pc"],0x60,0xa0)})
    # Whole text scan for item wrapper callers and candidate field-read anchors.
    calls=[];field_sites=[]
    for off in range(0,len(code)-3,4):
        pc=base+off;w=struct.unpack_from("<I",code,off)[0]
        br=branch_target(pc,w)
        if br and br[0]==0x2f1f0:calls.append((pc,br[1]))
        # Unsigned immediate LDRH/ LDRB. Broader field dataflow is unproven.
        opcode=w&0xffc00000;disp=(w>>10)&0xfff
        field=(disp*2 if opcode==0x79400000 else disp if opcode==0x39400000 else -1)
        if field not in (0x1a,0x22,0x26,0x3a):continue
        if field in (0x1a,0x22) and opcode!=0x79400000:continue
        if field in (0x26,0x3a) and opcode!=0x39400000:continue
        rn=(w>>5)&31;rt=w&31
        # Exact preceding LDR Xn,[X?,#8] in a small local window; only bounded candidates.
        predecessors=[]
        for delta in range(4,33,4):
            if off<delta:break
            prev=struct.unpack_from("<I",code,off-delta)[0]
            if (prev&0xffc00000)==0xf9400000 and (prev&31)==rn and ((prev>>10)&0xfff)==1:
                predecessors.append(hex(pc-delta));break
        if predecessors:field_sites.append({"pc":hex(pc),"field":hex(field),"instruction_word":f"{w:08x}",
            "base_reg":rn,"destination_reg":rt,"preceding_pointer_load":predecessors[0],"grade":"BOUNDED_POINTER_LOAD_CANDIDATE"})
    for pc,kind in calls:
        contexts.append({"kind":"wrapper_"+kind,"pc":hex(pc),"window":arm64_window(code,base,pc,0x40,0x180)})
    # Capstone context only for candidate windows; retain all candidate locations in CSV.
    for x in field_sites:
        if x["field"] in ("0x1a","0x22"):
            contexts.append({"kind":"candidate_field_load","pc":x["pc"],"field":x["field"],"window":arm64_window(code,base,int(x["pc"],16),0x28,0x80)})
    if field_sites:write(OUT/"candidate-item-field-loads.csv",field_sites,list(field_sites[0]))
    with (OUT/"selector-disassembly.jsonl").open("w",encoding="utf-8") as f:
        for row in contexts:f.write(json.dumps(row,ensure_ascii=False)+"\n")
    return {"original_main_sha256":SHA_MAIN,"text_bytes":len(code),"item_icon_literal_candidates":len(symbols),
      "item_icon_literal_xrefs":len(refs),"direct_wrapper_calls":sum(k=="BL" for _,k in calls),
      "direct_wrapper_tails":sum(k=="B" for _,k in calls),
      "candidate_pointer_field_sites":dict(Counter(x["field"] for x in field_sites)),
      "disassembly_windows":len(contexts),"native_selector_proven":False,"runtime_record_identity_proven":False}
def run():
    OUT.mkdir(parents=True,exist_ok=True)
    report={"source_item_sha256":SHA_ITEM,"record_audit":raw_record_audit(),"code_audit":code_audit()}
    dump(OUT/"summary.json",report);print(json.dumps(report,ensure_ascii=False,indent=2))
if __name__=="__main__":run()
