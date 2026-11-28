#!/usr/bin/env python3
"""M43.3: validate original key arithmetic and trace its actual caller consumers.
A numeric overlap with TEXINFO item labels is not a verified icon mapping.
"""
import hashlib,json,struct
from collections import Counter,defaultdict
from pathlib import Path
from Scripts.resources.m34_missing_image_recovery import rows,write,dump
from Scripts.resources.trace_native_species_item_callers import get_sections
from Scripts.resources.m20_native_species_item_targets import branch_target,arm64_window,SHA_MAIN,SHA_ITEM
OUT=Path("build/m43-conversion")
MAIN=Path("2.0.1/exefs/main")
ITEM=Path("UnPack/2.0.1/romfs/LD_C0_R.BIN/decoded/00983.bin")
I=Path("UnPack/2.0.1/Resources/Items/Native_2.0.1")
M43=Path("build/m43-accepted")
# Exact PCs from accepted M43.2, not inferred function identities.
ANCHORS={0xabf554:6000,0xabf6bc:6000,0xabf7cc:6000,0xabf8a0:4000,0xabfa04:4000}
DIRECT=0xabf720
def sha(b):return hashlib.sha256(b).hexdigest()
def raw_conversion(k,limit):
    n=k-11238
    return n if 1<=n<=limit else 0
def code_audit():
    from capstone import Cs,CS_ARCH_ARM64,CS_MODE_ARM,CS_GRP_CALL,CS_GRP_JUMP,CS_GRP_RET
    from capstone.arm64 import ARM64_OP_REG,ARM64_OP_IMM,ARM64_OP_MEM
    raw=MAIN.read_bytes();assert sha(raw)==SHA_MAIN
    fmt,parts=get_sections(raw);assert fmt=="NSO0"
    t=next(x for x in parts if x["name"]=="text");code,base=t["data"],t["mem_offset"]
    md=Cs(CS_ARCH_ARM64,CS_MODE_ARM);md.detail=True
    def ins(pc):
        o=pc-base
        return next(md.disasm(code[o:o+4],pc),None)
    def asm(pc):
        i=ins(pc);assert i
        return i.mnemonic+" "+i.op_str
    def entry(pc):
        # Recover nearest standard prologue in a bounded region only.
        for p in range(pc,pc-0x200,-4):
            i=ins(p)
            if i and i.mnemonic=="pacibsp":
                return p
        raise ValueError("no bounded prologue: "+hex(pc))
    expected_prefix=["ldrh w8, [x8, #0x1a]","sub w9, w8, #1","cmp w10, w9, uxth"]
    funcs={}
    verified=[]
    for pc,limit in ANCHORS.items():
        assert [asm(pc+4*i) for i in range(3)]==expected_prefix
        assert asm(pc+12).startswith("b.lo ")
        assert [asm(pc+4*i) for i in range(4,8)]==["mov w9, #-0x2be7","mov w10, #-0x2be6","add w9, w8, w9","add w8, w8, w10"]
        tail=["ubfx w9, w9, #4, #0xc","cmp w9, #0x177","csel w0, w8, wzr, lo"] if limit==6000 else ["cmp w9, #0xfa0","csel w0, w8, wzr, lo"]
        assert [asm(pc+4*(8+i)) for i in range(len(tail))]==tail
        assert asm(pc-12) in ("ldr x9, [x9, #0xc58]","cmp x8, #0") or asm(pc-8) in ("cmp x8, #0","ldr x9, [x9, #0xc58]")
        f=entry(pc);funcs[f]={"entry":hex(f),"field_read":hex(pc),"range_max":limit,"entry_grade":"NEAREST_BOUNDED_PACIBSP","kind":"LOOKUP_THEN_KEY_CONVERSION"}
        verified.append({"field_read":hex(pc),"entry_candidate":hex(f),"max_result":limit,"window":arm64_window(code,base,pc,0x90,0x50)})
    direct=["mov w9, #-0x2be7","mov w8, #-0x2be6","add w9, w0, w9","add w8, w0, w8","ubfx w9, w9, #2, #0xe","cmp w9, #0x465","csel w0, w8, wzr, lo"]
    assert [asm(DIRECT+4*i) for i in range(len(direct))]==direct
    funcs[DIRECT]={"entry":hex(DIRECT),"field_read":"","range_max":4500,"entry_grade":"EXACT_ARITHMETIC_ENTRY_CANDIDATE","kind":"KEY_ARGUMENT_CONVERSION"}
    # Include nearby direct key getters and alternate resource lookup as distinct candidates.
    for pc in (0xabc5fc,0xabf368,0xabf4a8,0xa9f660):
        assert asm(pc)=="ldrh w0, [x8, #0x1a]"
        f=entry(pc)
        funcs[f]={"entry":hex(f),"field_read":hex(pc),"range_max":None,"entry_grade":"NEAREST_BOUNDED_PACIBSP","kind":"RAW_KEY_GETTER"}
    for f in (0x104f560,0x104f420,0xabc4e0):
        funcs[f]={"entry":hex(f),"field_read":"","range_max":None,"entry_grade":"M43.2_EXACT_BL_TARGET","kind":"ADJACENT_RESOURCE_LOOKUP"}
    # The target can be an internal entry label. Preserve all original BL/B refs;
    # no guessed function start from arbitrary zero padding.
    by_target=defaultdict(list)
    for off in range(0,len(code)-3,4):
        pc=base+off;d=branch_target(pc,struct.unpack_from("<I",code,off)[0])
        if d and d[0] in funcs:by_target[d[0]].append((pc,d[1]))
    result=[];windows=[]
    # Track returned W0/X0 through ordinary register moves only. Stop at unknown
    # branch/call, including indirect call; these are bounded value-flow candidates.
    for target,func in sorted(funcs.items()):
        refs=by_target[target]
        func["direct_BL_count"]=sum(k=="BL" for _,k in refs);func["direct_B_count"]=sum(k=="B" for _,k in refs)
        for pc,kind in refs:
            row={"target":hex(target),"target_kind":func["kind"],"caller_pc":hex(pc),"branch_kind":kind,
                "first_return_use":"","next_call_pc":"","next_call_target":"","argument_regs":"","stop_reason":"TAIL_BRANCH" if kind=="B" else "BOUNDED_WINDOW",
                "icon_consumer_verified":0}
            tracked={0}
            if kind=="BL":
                for at in range(pc+4,pc+0x84,4):
                    i=ins(at)
                    if not i:row["stop_reason"]="UNDECODABLE";break
                    def regnum(reg):
                        s=i.reg_name(reg)
                        return int(s[1:]) if s.startswith(("w","x")) and s[1:].isdigit() else None
                    reads,writes=i.regs_access()
                    rs={regnum(r) for r in reads}-{None};ws={regnum(r) for r in writes}-{None}
                    if i.group(CS_GRP_CALL):
                        args=sorted(tracked&set(range(8)))
                        row.update(next_call_pc=hex(at),next_call_target=i.op_str,argument_regs=";".join("x"+str(n) for n in args),stop_reason="NEXT_CALL_CANDIDATE" if args else "CALL_WITHOUT_TRACKED_ARGUMENT")
                        break
                    if i.group(CS_GRP_JUMP) or i.group(CS_GRP_RET):
                        row["stop_reason"]="CONTROL_FLOW_BOUNDARY";break
                    if rs&tracked and not row["first_return_use"]:
                        row["first_return_use"]=hex(at)+" "+i.mnemonic+" "+i.op_str
                    mov=(i.mnemonic=="mov" and len(i.operands)==2 and all(o.type==ARM64_OP_REG for o in i.operands))
                    src=regnum(i.operands[1].reg) if mov else None
                    dst=regnum(i.operands[0].reg) if mov else None
                    carry=mov and src in tracked and dst is not None
                    tracked-=ws
                    if carry:tracked.add(dst)
                    if not tracked:row["stop_reason"]="RETURN_REGISTERS_OVERWRITTEN_OR_TRANSFORMED";break
            result.append(row)
            windows.append({"target":hex(target),"caller_pc":hex(pc),"kind":kind,"bounded_return_flow":row,
                "window":arm64_window(code,base,pc,0x50,0x90)})
    write(OUT/"conversion-functions.csv",list(funcs.values()),list(next(iter(funcs.values()))))
    if result:write(OUT/"conversion-caller-consumers.csv",result,list(result[0]))
    with (OUT/"conversion-callers.jsonl").open("w",encoding="utf-8") as f:
        for x in windows:f.write(json.dumps(x)+"\n")
    dump(OUT/"verified-conversion-instructions.json",verified)
    return {"original_main_sha256":SHA_MAIN,"verified_lookup_arithmetic_sites":len(ANCHORS),"verified_argument_arithmetic_sites":1,
        "entry_candidates":len(funcs),"direct_caller_refs":len(result),"bounded_next_call_argument_candidates":sum(bool(x["argument_regs"]) for x in result),"icon_consumer_verified":False}
def data_audit():
    b=ITEM.read_bytes();assert sha(b)==SHA_ITEM and len(b)==64+4600*68
    rec={i:b[64+i*68:64+(i+1)*68] for i in range(4600)}
    key=lambda i:int.from_bytes(rec[i][0x1a:0x1c],"little")
    nameidx=lambda i:int.from_bytes(rec[i][0x22:0x24],"little")
    icons={int(x["item_id"]):x for x in rows(I/"native_icon_complete_catalog.csv")}
    names={int(x["item_id"]):x for x in rows(I/"native_item_catalog.csv")}
    missing=rows(M43/"missing-item-inventory.csv");assert len(missing)==2040
    out=[]
    for x in missing:
        i=int(x["item_id"]);assert sha(rec[i])==x["source_record_sha256"]
        k=key(i);j=raw_conversion(k,6000);mapped=j in icons and j!=0
        out.append({"item_id":i,"source_name":names[i]["zhs"],"raw_0x26":rec[i][0x26],"raw_0x3a":rec[i][0x3a],
          "key_0x1a":k,"conversion_4000":raw_conversion(k,4000),"conversion_4500":raw_conversion(k,4500),"conversion_6000":j,
          "matches_existing_item_png_number":int(mapped),"target_name":names[j]["zhs"] if mapped else "",
          "target_raw_key":key(j) if mapped else "","target_key_self_consistent":int(mapped and raw_conversion(key(j),6000)==j),
          "same_name_index":int(mapped and nameidx(i)==nameidx(j)),
          "candidate_png_sha256":icons[j]["native_png_sha256"] if mapped else "",
          "evidence_grade":"ORIGINAL_ARITHMETIC_NUMERIC_OVERLAP_ONLY","icon_consumer_verified":0})
    write(OUT/"all-missing-key-conversions.csv",out,list(out[0]))
    stats=[]
    for k in sorted({x["raw_0x26"] for x in out}):
        a=[x for x in out if x["raw_0x26"]==k]
        stats.append({"raw_0x26":k,"missing":len(a),"in_4000_range":sum(bool(x["conversion_4000"]) for x in a),
          "png_number_overlap":sum(x["matches_existing_item_png_number"] for x in a),
          "same_name_index":sum(x["same_name_index"] for x in a),"target_key_self_consistent":sum(x["target_key_self_consistent"] for x in a)})
    write(OUT/"conversion-group-audit.csv",stats,list(stats[0]))
    g=next(x for x in stats if x["raw_0x26"]==18)
    assert (g["missing"],g["png_number_overlap"],g["same_name_index"],g["target_key_self_consistent"])==(924,888,766,881)
    assert sum(x["matches_existing_item_png_number"] for x in out)==1997
    assert sum(raw_conversion(key(i),6000)==i for i in icons)==1570
    # Show all existing exact item-number images as negative/positive controls.
    controls=[{"item_id":i,"key_0x1a":key(i),"conversion":raw_conversion(key(i),6000),
       "self_matches":int(raw_conversion(key(i),6000)==i),"source_name":names[i]["zhs"]} for i in sorted(icons)]
    write(OUT/"existing-icon-number-controls.csv",controls,list(controls[0]))
    return {"missing":2040,"arithmetic_6000_png_number_overlap":1997,"arithmetic_4000_png_number_overlap":sum(bool(x["conversion_4000"]) and x["matches_existing_item_png_number"] for x in out),
      "group18":g,"existing_icon_number_controls":len(icons),"existing_icon_self_number_matches":1570,"new_verified_item_image_bindings":0}
def run():
    OUT.mkdir(parents=True,exist_ok=True)
    report={"source_item_sha256":SHA_ITEM,"data_audit":data_audit(),"code_audit":code_audit(),
        "runtime_record_identity_proven":False,"icon_selector_proven":False}
    dump(OUT/"summary.json",report);print(json.dumps(report,ensure_ascii=False,indent=2))
if __name__=="__main__":run()
