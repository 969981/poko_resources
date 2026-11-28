#!/usr/bin/env python3
"""M33: resolve static registration consumers and prepare runtime target witnesses."""
import argparse,hashlib,json,struct
from collections import Counter
from pathlib import Path
from Scripts.resources.trace_native_species_item_callers import get_sections
from Scripts.resources.m20_native_species_item_targets import MAIN,ITEM,SHA_MAIN,SHA_ITEM,arm64_window,branch_target
from Scripts.resources.m32_runtime_consumer_provenance import sweep

CLASSES=[
 ("StaticScreenLayoutTextures",0xbb8558,0x34963b0,0x34963b8,0x366e6f0,0x32f0ee0,0x79991e79,0xce854c,0xbb85cc,(0xbb8570,0xbb85b4,0xbb85fc),0xbb85b8,(0xbb8578,0xbb8604)),
 ("ScreenLayoutTexturePackSettings",0xbe19b4,0x349c2e0,0x349c2e8,0x367ad40,0x33135c8,0x9d1afa46,0xdd1b48,0xbe1a28,(0xbe19cc,0xbe1a10,0xbe1a58),0xbe1a14,(0xbe19d4,0xbe1a60))]
SHARED=0x1fdc1e0
# Opcode checks at sites are re-derived from original code; these labels describe register roles only.
POINTS={
 "wrapper":{"v1":0x2f238,"v1_return":0x2f23c,"v2":0x2f258},
 "loop_a":{"v1":0xe5aa24,"v2":0xe5aa38,"v2_return":0xe5aa3c,"record":0xe5aa60},
 "loop_b":{"v1":0x10289cc,"v2":0x10289e0,"v2_return":0x10289e4,"record":0x10289f4},
 "kids":{"property":0x1fe4fdc},
}
OPS={0x2f238:0xd63f0100,0x2f23c:0xb4000100,0x2f258:0xd61f0040,
 0xe5aa24:0xd63f0100,0xe5aa38:0xd63f0100,0xe5aa3c:0xb4fffd20,0xe5aa60:0x39409900,
 0x10289cc:0xd63f0100,0x10289e0:0xd63f0100,0x10289e4:0xb4fffd20,0x10289f4:0x39409915,
 0x1fe4fdc:0xd63f0100}
SAMPLES=(6,101,302,532,1291)

def digest(b):return hashlib.sha256(b).hexdigest()
def mapped(parts,va,n):
    for p in parts:
        i=va-p["mem_offset"]
        if 0<=i and i+n<=len(p["data"]):return p["name"],bytes(p["data"][i:i+n])
    raise ValueError(f"unmapped original address {va:#x}")
def code_bytes(parts,va,n):
    section,b=mapped(parts,va,n)
    if section!="text":raise ValueError("not original text")
    return b
def word(parts,pc):return struct.unpack("<I",code_bytes(parts,pc,4))[0]
def pointer(parts,va):
    section,b=mapped(parts,va,8)
    if section!="data":raise ValueError("not initialized data")
    return struct.unpack("<Q",b)[0]
def dump(path,value):path.write_text(json.dumps(value,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
def inputs():
    raw=MAIN.read_bytes();item=ITEM.read_bytes()
    if digest(raw)!=SHA_MAIN or digest(item)!=SHA_ITEM:raise ValueError("original digest mismatch")
    if len(item)!=64+4600*68 or struct.unpack_from("<II",item)!=(4600,3):raise ValueError("original item layout")
    kind,parts=get_sections(raw)
    if kind!="NSO0":raise ValueError("NSO0 required")
    return parts,item

def survey(out):
    parts,item=inputs();t=next(x for x in parts if x["name"]=="text");code=t["data"];base=t["mem_offset"]
    refs,_,_,_,_=sweep(code,base)
    rows=[]
    for label,start,g,tg,obj,vt,th,prop,store,loads,tload,tails in CLASSES:
        related=[r for r in refs if int(r["address"],16) in (g,tg)]
        assert {int(r["use_pc"],16) for r in related}==set(loads+(tload,))
        assert pointer(parts,g)==obj and pointer(parts,tg)+0x10==vt
        assert pointer(parts,vt+0x10)==0x1fe4fa0 and pointer(parts,vt+0x18)==prop
        assert word(parts,store)==0xa9002428 # stp x8,x9,[x1]
        assert word(parts,store-4)==0x91004108 # add x8,x8,#0x10
        for pc in tails:assert branch_target(pc,word(parts,pc))==(SHARED,"B")
        window=arm64_window(code,base,start,0,0xb0)
        rows.append({"class":label,"class_hash":hex(th),"initializer":hex(start),
          "class_cell":hex(g),"table_cell":hex(tg),"initialized_object":hex(obj),
          "installed_vptr":hex(vt),"store_pc":hex(store),"class_load_sites":[hex(x) for x in loads],
          "table_load_site":hex(tload),"shared_tail_sites":[hex(x) for x in tails],
          "source_xrefs":related,"initializer_window":window,"grade":"STATIC_CLASS_REGISTRATION_NOT_GAME_ENTITY"})
    incoming=[]
    for i,(w,) in enumerate(struct.iter_unpack("<I",code[:len(code)&~3])):
        pc=base+4*i;br=branch_target(pc,w)
        if br and br[0]==SHARED:incoming.append({"pc":hex(pc),"kind":br[1]})
    out.mkdir(parents=True,exist_ok=True)
    dump(out/"class-global-registration.json",rows)
    dump(out/"common-registrar-xrefs.json",incoming)
    dump(out/"common-registrar-window.json",arm64_window(code,base,SHARED,0,0x400))
    plan={}
    for mode,sites in POINTS.items():
        plan[mode]={}
        for name,pc in sites.items():
            assert word(parts,pc)==OPS[pc],hex(pc)
            plan[mode][name]={"rva":hex(pc),"opcode_le":code_bytes(parts,pc,4).hex()}
    dump(out/"runtime-probe-plan.json",{"schema":"M33_PLAN_V1","main_sha256":SHA_MAIN,"item_sha256":SHA_ITEM,"modes":plan,"item_ids":SAMPLES})
    dump(out/"dispatch-windows.json",{hex(pc):arm64_window(code,base,pc,0x24,0x30) for pc in OPS})
    summary={"source_main_sha256":SHA_MAIN,"source_item_sha256":SHA_ITEM,
      "class_global_load_sites":sum(len(x["class_load_sites"]) for x in rows),"table_global_load_sites":2,
      "verified_shared_registration_tail_sites":4,"shared_registration_target":hex(SHARED),
      "direct_incoming_to_shared_target":len(incoming),"direct_incoming_by_kind":dict(Counter(x["kind"] for x in incoming)),
      "runtime_probe_modes":list(plan),"runtime_probe_sites":len(OPS),"runtime_target_identity_proven":False,
      "runtime_item_loader_proven":False,"runtime_species_selection_proven":False}
    dump(out/"summary.json",summary);print(json.dumps(summary,indent=2))
    for r in rows:print(r["class"],"loads",r["class_load_sites"],"store",r["store_pc"],"tail",r["shared_tail_sites"])

def validate(trace,out):
    parts,item=inputs()
    lines=[json.loads(line) for line in trace.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not lines:raise ValueError("empty trace")
    h=lines[0]
    if h.get("schema")!="M33_RUNTIME_V1" or h.get("event")!="session" or h.get("main_sha256")!=SHA_MAIN or h.get("item_sha256")!=SHA_ITEM:raise ValueError("session identity")
    mode=h["mode"];sites=POINTS[mode];base=int(h["base"],16)
    if base<=0 or base%4096:raise ValueError("guest base")
    targets=Counter();exact_ids=set();clusters={};matches=[];failures=[];last={};pairs=Counter();returned={}
    for seq,e in enumerate(lines[1:],1):
        if e.get("seq")!=seq or e.get("event") not in sites:raise ValueError("trace sequence/site")
        label=e["event"];pc=sites[label]
        if e.get("opcode_le")!=code_bytes(parts,pc,4).hex() or int(e["pc"],16)!=base+pc:raise ValueError("mapped opcode mismatch")
        thread=tuple(e["thread"])
        if not thread:raise ValueError("missing thread identity")
        if "error" in e:failures.append({"seq":seq,"reason":e["error"]});last.pop(thread,None);returned.pop(thread,None);continue
        if label in ("v1","v2","property"):
            if e["target"]!=e["slot_target"]:raise ValueError("vtable slot and register disagree")
            addr=int(e["target"],16);rva=addr-base
            b=bytes.fromhex(e["target_code_hex"])
            if len(b)!=128:raise ValueError("target code length")
            try:original=code_bytes(parts,rva,128)
            except ValueError:original=None
            if original!=b:
                failures.append({"seq":seq,"reason":"target code outside original text or mismatch","candidate_rva":hex(rva)})
                last.pop(thread,None);returned.pop(thread,None);continue
            targets[(label,hex(rva))]+=1
            if label=="v1":
                last[thread]={"id":e["item_id"],"target":hex(rva),"return":None};returned.pop(thread,None)
            elif label=="v2":
                prev=last.pop(thread,None)
                if prev and prev["id"]==e["item_id"] and (mode!="wrapper" or prev["return"]==e["object"]):
                    pairs[(prev["target"],hex(rva))]+=1
                returned[thread]={"id":e["item_id"],"target":hex(rva),"record":None}
        elif label=="v1_return":
            if thread in last:last[thread]["return"]=e["returned_object"]
        elif label=="v2_return":
            prev=returned.get(thread)
            if prev:prev["record"]=e.get("record_ptr")
        elif label=="record":
            iid=int(e["item_id"]);ptr=int(e["record_ptr"],16)
            prev=returned.pop(thread,None)
            if not 0<=iid<4600:raise ValueError("invalid item id")
            b=bytes.fromhex(e["record_hex"]);src=item[64+iid*68:64+(iid+1)*68]
            if len(b)!=68:raise ValueError("record size")
            if b==src and ptr!=base+0x35b6128 and prev and prev["id"]==iid and prev["record"]==e["record_ptr"]:
                exact_ids.add(iid);clusters.setdefault(hex(ptr-iid*68),set()).add(iid)
                matches.append({"seq":seq,"item_id":iid,"record_ptr":hex(ptr),"method_rva":prev["target"],"sha256":digest(b)})
            else:failures.append({"seq":seq,"reason":"record mismatch, fallback or missing same-thread return linkage"})
    result={"trace":str(trace),"mode":mode,"code_matched_targets":[{"event":k[0],"rva":k[1],"hits":v} for k,v in targets.items()],
      "same_thread_v1_v2_pairs":[{"v1_rva":k[0],"v2_rva":k[1],"hits":v} for k,v in pairs.items()],
      "linked_exact_record_ids":sorted(exact_ids),"pointer_base_candidates":{k:sorted(v) for k,v in clusters.items()},
      "linked_exact_records":matches,"unmatched_or_read_errors":failures,
      "grade":"OPCODE_AND_TARGET_BYTES_CHECKED_OBSERVATION_NOT_LOADER_PROOF",
      "runtime_item_loader_proven":False,"official_enum_proven":False,"runtime_species_selection_proven":False}
    out.mkdir(parents=True,exist_ok=True);dump(out/"runtime-validation.json",result);print(json.dumps(result,indent=2))

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path,default=Path("build/m33"));p.add_argument("--trace",type=Path);a=p.parse_args()
    if a.trace:validate(a.trace,a.out)
    else:survey(a.out)
