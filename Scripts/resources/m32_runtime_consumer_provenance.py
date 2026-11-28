#!/usr/bin/env python3
"""M32: static exact-address xrefs and bounded consumer windows, never runtime proof."""
import argparse,hashlib,json,struct
from pathlib import Path
from collections import Counter
from Scripts.resources.trace_native_species_item_callers import get_sections
from Scripts.resources.m20_native_species_item_targets import MAIN,ITEM,SHA_MAIN,SHA_ITEM,arm64_window,branch_target

GLOBALS={
  0x34963b0:"static_texture_class_global",0x34963b8:"static_texture_table_global",
  0x349c2e0:"texture_pack_class_global",0x349c2e8:"texture_pack_table_global",
  0x32f0ee0:"static_texture_method_table",0x33135c8:"texture_pack_method_table",
  0x366e6f0:"static_texture_bss_object",0x367ad40:"texture_pack_bss_object",
  0x35618f0:"item_registry_global",
}
TARGETS={0x1fe4fa0:"common_property_enumerator",0xce854c:"static_texture_property_method",
  0xdd1b48:"texture_pack_property_method",0xbb8558:"static_texture_registration",
  0xbe19b4:"texture_pack_registration",0x2f1f0:"two_stage_item_wrapper",
  0xabba30:"item_related_shared_callee",0x2e74b0:"item_loop_candidate_callee",
  0xa6f92c:"item_loop_candidate_callee"}
ANCHORS={0x1fe4fdc:"generic_slot18_blr",0x2f238:"item_slot38_blr",
  0x2f258:"item_slot30_tail",0xe5aa38:"item_loop_A_dispatch",
  0x10289e0:"item_loop_B_dispatch",0xabbb48:"item_predicate_dispatch",
  0xe5aa60:"field26_A",0x10289f4:"field26_B",0x1028a38:"field39_B",
  0xabbb64:"field3a_A",0xabbbd4:"field3a_B"}
# Adjacent ADRP plus ADD/LDR/STR only. Nonadjacent windows are separately labelled candidates.
def page_address(word,pc):
    if word&0x9f000000!=0x90000000:return None
    imm=((word>>29)&3)|(((word>>5)&0x7ffff)<<2)
    if imm&(1<<20):imm-=1<<21
    return ((pc&~0xfff)+(imm<<12),word&31)

def use_address(word,page,reg):
    if (word>>5)&31!=reg:return None
    if word&0xff000000==0x91000000:
        return page+(((word>>10)&0xfff)<<(12 if word&(1<<22) else 0)),"ADD_ADDRESS"
    op=word&0xffc00000
    if op in (0xf9400000,0xf9000000):
        return page+(((word>>10)&0xfff)*8),("LDR_U64" if op==0xf9400000 else "STR_U64")
    return None

def movz(word):
    if word&0x7f800000!=0x52800000:return None
    return (((word>>5)&0xffff)<<(16*((word>>21)&3)),word&31)

def sweep(code,base):
    refs=[];calls=[];constants=[];counts=Counter();pages={a&~0xfff for a in GLOBALS}
    for off,(w,) in enumerate(struct.iter_unpack("<I",code[:len(code)&~3])):
        pc=base+4*off
        page=page_address(w,pc)
        if page and page[0] in pages and off*4+8<=len(code):
            for step in range(1,min(6,(len(code)//4)-off-1)+1):
                w2=struct.unpack_from("<I",code,4*(off+step))[0]
                u=use_address(w2,*page)
                if not u or u[0] not in GLOBALS:continue
                refs.append({"adrp_pc":hex(pc),"use_pc":hex(pc+step*4),"address":hex(u[0]),"name":GLOBALS[u[0]],"operation":u[1],"word1":f"{w:08x}","word2":f"{w2:08x}","grade":"ADJACENT_ADDRESS_ENCODING" if step==1 else "BOUNDED_NONADJACENT_CANDIDATE_LIVENESS_UNPROVEN"})
                counts[GLOBALS[u[0]]]+=1
        br=branch_target(pc,w)
        if br and br[0] in TARGETS:
            calls.append({"pc":hex(pc),"target":hex(br[0]),"name":TARGETS[br[0]],"branch":br[1]})
        m=movz(w)
        if m and m[0] in (4600,68,312800,312864):
            constants.append((pc,m[0],m[1]))
    # Co-occurrence is triage only, not allocation, record address or loader proof.
    near=[]
    for i,(pc,v,reg) in enumerate(constants):
        if v!=4600:continue
        for q,v2,r2 in constants[max(0,i-100):i+101]:
            if v2!=4600 and abs(q-pc)<=0x180:
                near.append({"count_pc":hex(pc),"other_pc":hex(q),"other_value":v2,"count_register":reg,"other_register":r2})
    return refs,calls,near,dict(counts),len(constants)

def dump(p,obj):
    p.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")

def selftest():
    # ADRP x8, same page; ADD x8,x8,#0x8f0 and LDR x0,[x8,#0x10].
    assert page_address(0x90000008,0x3561000)==(0x3561000,8)
    assert use_address(0x9123c108,0x3561000,8)==(0x35618f0,"ADD_ADDRESS")
    assert use_address(0xf9400900,0x35618f0,8)==(0x3561900,"LDR_U64")
    assert use_address(0xf9000100,0x35618f0,8)==(0x35618f0,"STR_U64")
    assert movz(0x52823f1c)==(4600,28)
    print("M32 decoder tests passed")

def run(out):
    raw=MAIN.read_bytes(); item=ITEM.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=SHA_MAIN or hashlib.sha256(item).hexdigest()!=SHA_ITEM:
        raise ValueError("pinned source digest differs")
    if len(item)!=64+4600*68 or struct.unpack_from("<II",item)!=(4600,3):raise ValueError("item table header")
    kind,parts=get_sections(raw)
    if kind!="NSO0":raise ValueError("NSO0 required")
    text=next(p for p in parts if p["name"]=="text");code=text["data"];base=text["mem_offset"]
    refs,calls,near,counts,n=sweep(code,base)
    out.mkdir(parents=True,exist_ok=True)
    dump(out/"global-address-xrefs.json",refs)
    dump(out/"direct-callers.json",calls)
    dump(out/"count-stride-cooccurrence.json",near)
    windows={}
    for pc,label in {**ANCHORS,**TARGETS}.items():
        windows[hex(pc)]={"label":label,"instructions":arm64_window(code,base,pc,0x100,0x180)}
    dump(out/"anchored-consumer-disassembly.json",windows)
    samples=[]
    for iid in (6,101,302,532,1291):
        b=item[64+iid*68:64+(iid+1)*68]
        samples.append({"id":iid,"file_offset":64+iid*68,"record_sha256":hashlib.sha256(b).hexdigest(),"record_hex":b.hex(),"name_index":struct.unpack_from("<H",b,0x22)[0],"raw_26":b[0x26],"raw_39":b[0x39],"raw_3a":b[0x3a]})
    dump(out/"item-record-witness-baselines.json",samples)
    report={"source_main_sha256":SHA_MAIN,"source_item_sha256":SHA_ITEM,"text_bytes":len(code),"address_xrefs":len(refs),"address_xrefs_by_label":counts,"direct_callers":len(calls),"direct_callers_by_target":dict(Counter(x["name"] for x in calls)),"literal_candidates":n,"count_stride_near_candidates":len(near),"anchor_windows":len(windows),"runtime_icon_selector_proven":False,"runtime_00983_loader_proven":False,"official_category_enum_proven":False,"excluded_false_983_route":"OpenSSL NID 983 / md_gost12_512","limits":"bounded aligned static scan; nonadjacent register liveness, indirect dispatch, PAC, control-flow and gameplay context not established"}
    dump(out/"summary.json",report);print(json.dumps(report,indent=2))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");p.add_argument("--out",type=Path,default=Path("build/m32"));a=p.parse_args()
    if a.self_test:selftest()
    else:run(a.out)
