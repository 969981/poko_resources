#!/usr/bin/env python3
"""M43.4: original conversion result consumers; inspect bounded callee bodies and argument sinks.
No icon, animation, or resource selector semantics inferred from numeric overlap.
"""
import hashlib,json,struct
from collections import Counter,defaultdict,deque
from pathlib import Path
from Scripts.resources.m34_missing_image_recovery import rows,write,dump
from Scripts.resources.trace_native_species_item_callers import get_sections
from Scripts.resources.m20_native_species_item_targets import SHA_MAIN,branch_target
from capstone import Cs,CS_ARCH_ARM64,CS_MODE_ARM,CS_GRP_CALL,CS_GRP_JUMP,CS_GRP_RET
from capstone.arm64 import ARM64_OP_REG,ARM64_OP_IMM,ARM64_OP_MEM
OUT=Path("build/m43-consumers")
PRIOR=Path("build/m43-conversion-accepted")
MAIN=Path("2.0.1/exefs/main")
SEEDS={0xa7d5d4:2,0xa7ba84:2,0xa7d790:2,0xed2fc4:1,0xa7d6b4:2}
EXTRA=(0x104f560,0x104f420,0xa834b4,0xed1b3c,0xa7b720,0xa7dee0)
def run():
    OUT.mkdir(parents=True,exist_ok=True)
    raw=MAIN.read_bytes();assert hashlib.sha256(raw).hexdigest()==SHA_MAIN
    fmt,parts=get_sections(raw);assert fmt=="NSO0"
    t=next(x for x in parts if x["name"]=="text");code,base=t["data"],t["mem_offset"]
    md=Cs(CS_ARCH_ARM64,CS_MODE_ARM);md.detail=True
    end=base+len(code)
    def word(pc):return struct.unpack_from("<I",code,pc-base)[0]
    def ins(pc):
        if not base<=pc<=end-4 or pc%4:return None
        return next(md.disasm(code[pc-base:pc-base+4],pc),None)
    def fmt(i):return i.mnemonic+" "+i.op_str
    def rn(i,r):
        s=i.reg_name(r)
        return int(s[1:]) if s.startswith(("w","x")) and s[1:].isdigit() else None
    prior=rows(PRIOR/"conversion-caller-consumers.csv")
    assert len(prior)==38
    edges=[]
    for x in prior:
        if not x["argument_regs"]:continue
        pc=int(x["caller_pc"],16);target=int(x["target"],16)
        call=int(x["next_call_pc"],16);sink=int(x["next_call_target"].removeprefix("#"),16)
        assert branch_target(pc,word(pc))==(target,"BL")
        assert branch_target(call,word(call))==(sink,"BL")
        assert sink in SEEDS and x["argument_regs"]=="x"+str(SEEDS[sink])
        # Byte-verify the intervening original move and absence of clobber to argument register.
        arg=SEEDS[sink];w0_live=True;arg_live=False;move=None
        for at in range(pc+4,call,4):
            i=ins(at);assert i and not any(i.group(g) for g in (CS_GRP_CALL,CS_GRP_JUMP,CS_GRP_RET))
            reads,writes=i.regs_access();ws={rn(i,r) for r in writes}
            is_move=(i.mnemonic=="mov" and len(i.operands)==2 and all(o.type==ARM64_OP_REG for o in i.operands) and rn(i,i.operands[0].reg)==arg and rn(i,i.operands[1].reg)==0)
            if arg in ws:arg_live=is_move and w0_live
            if is_move and arg_live:move=at
            if 0 in ws:w0_live=False
        assert arg_live and move
        edges.append({**x,"verified_move_pc":hex(move),"verified_direct_argument_transfer":1})
    assert len(edges)==17 and Counter(int(x["next_call_target"].removeprefix("#"),16) for x in edges)==Counter({0xa7d5d4:7,0xa7ba84:5,0xa7d790:2,0xed2fc4:2,0xa7d6b4:1})
    write(OUT/"verified-conversion-consumer-edges.csv",edges,list(edges[0]))
    # Bounded conservative CFG: propagate identity only through register moves.
    # Record arithmetic, memory stores, and downstream calls as sinks, not semantics.
    def trace(start,arg):
        q=deque([(start,frozenset({arg}))]);seen=set();sinks=[];children=set();decoded={}
        upper=min(start+0x500,end)
        while q and len(seen)<4096:
            pc,live=q.popleft()
            if not start<=pc<upper or (pc,live) in seen:continue
            seen.add((pc,live))
            i=ins(pc)
            if i is None:continue
            if pc!=start and i.mnemonic in ("pacibsp","paciasp","udf"):continue
            decoded[pc]={"pc":hex(pc),"word":f"{word(pc):08x}","asm":fmt(i)}
            reads,writes=i.regs_access()
            rs={rn(i,r) for r in reads}-{None};ws={rn(i,r) for r in writes}-{None}
            used=rs&live
            def event(kind,**kw):
                sinks.append({"entry":hex(start),"pc":hex(pc),"kind":kind,"assembly":fmt(i),"tracked_registers":";".join(map(str,sorted(live))),**kw})
            if i.group(CS_GRP_RET) or i.mnemonic in ("retab","retaa"):
                if 0 in live:event("RETURN_IDENTITY")
                continue
            if i.group(CS_GRP_CALL):
                args=sorted(live&set(range(8)))
                d=branch_target(pc,word(pc))
                if args:
                    event("DIRECT_CALL_ARGUMENT" if d else "INDIRECT_CALL_ARGUMENT",target=hex(d[0]) if d else i.op_str,argument_regs=";".join(map(str,args)))
                    if d:
                        for a in args:children.add((d[0],a))
                live=frozenset(live-set(range(19)))
                q.append((pc+4,live));continue
            if i.group(CS_GRP_JUMP):
                dest=next((o.imm for o in reversed(i.operands) if o.type==ARM64_OP_IMM),None)
                if used:event("BRANCH_PREDICATE_CANDIDATE")
                if dest is not None and start<=dest<upper:q.append((dest,live))
                elif dest is not None and i.mnemonic=="b":
                    args=sorted(live&set(range(8)))
                    if args:
                        event("TAIL_ARGUMENT",target=hex(dest),argument_regs=";".join(map(str,args)))
                        for a in args:children.add((dest,a))
                elif dest is None and used:event("INDIRECT_BRANCH_USE")
                if i.mnemonic not in ("b","br","braa","brab"):q.append((pc+4,live))
                continue
            mov=(i.mnemonic=="mov" and len(i.operands)==2 and all(o.type==ARM64_OP_REG for o in i.operands))
            src=rn(i,i.operands[1].reg) if mov else None
            dst=rn(i,i.operands[0].reg) if mov else None
            new=set(live)-ws
            if mov and src in live and dst is not None:new.add(dst)
            elif used:
                mem=next((o for o in i.operands if o.type==ARM64_OP_MEM),None)
                event("MEMORY_USE" if mem else "NON_IDENTITY_USE",memory_displacement=hex(mem.mem.disp) if mem else "")
            q.append((pc+4,frozenset(new)))
        unique={json.dumps(x,sort_keys=True):x for x in sinks}
        return list(unique.values()),children,list(decoded.values()),len(seen)
    traces=[];all_sinks=[];next_seeds=set()
    for f,arg in SEEDS.items():
        sinks,children,body,states=trace(f,arg)
        all_sinks+=sinks;next_seeds|=children
        traces.append({"entry":hex(f),"argument":arg,"depth":0,"states":states,"decoded":sorted(body,key=lambda x:int(x["pc"],16))})
    # One downstream expansion, capped by evidence and bounded by function-local windows.
    next_seeds=sorted(next_seeds-set(SEEDS.items()))
    if len(next_seeds)>80:raise ValueError("unexpected downstream expansion")
    for f,arg in next_seeds:
        if not base<=f<end:continue
        sinks,_,body,states=trace(f,arg);all_sinks+=sinks
        traces.append({"entry":hex(f),"argument":arg,"depth":1,"states":states,"decoded":sorted(body,key=lambda x:int(x["pc"],16))})
    if all_sinks:write(OUT/"bounded-argument-sinks.csv",all_sinks,sorted({k for x in all_sinks for k in x}))
    # Keep original instruction windows for all primary and additional candidates.
    windows=[]
    for pc in sorted(set(SEEDS)|set(EXTRA)):
        body=[]
        for at in range(pc,min(end,pc+0x240),4):
            i=ins(at)
            if not i:break
            if at!=pc and i.mnemonic in ("pacibsp","paciasp","udf"):break
            body.append({"pc":hex(at),"word":f"{word(at):08x}","asm":fmt(i)})
        windows.append({"entry_or_anchor":hex(pc),"bounded_window":body})
    # +0xc6 field write at all three known sites. Nearby reads are candidates only.
    cache_writes=[0xed11c8,0xed3190,0x102f4ec]
    for pc in cache_writes:
        i=ins(pc);assert i.mnemonic=="strh" and "#0xc6]" in i.op_str and i.op_str.startswith("w0,")
    wanted=set(SEEDS)|{f for f,a in next_seeds}
    direct=defaultdict(Counter);cache_reads=[]
    for off in range(0,len(code)-3,4):
        pc=base+off;w=struct.unpack_from("<I",code,off)[0]
        d=branch_target(pc,w)
        if d and d[0] in wanted:direct[d[0]][d[1]]+=1
        if (w&0xffc00000)==0x79400000 and ((w>>10)&0xfff)*2==0xc6:
            if any(abs(pc-p)<=0x3000 for p in cache_writes):
                i=ins(pc);cache_reads.append({"pc":hex(pc),"assembly":fmt(i),"grade":"NEARBY_FIELD_OFFSET_ONLY_RECEIVER_UNPROVEN"})
    if cache_reads:write(OUT/"cache-c6-nearby-reads.csv",cache_reads,list(cache_reads[0]))
    with (OUT/"callee-bounded-cfg.jsonl").open("w") as f:
        for x in traces:f.write(json.dumps(x)+"\n")
    dump(OUT/"callee-original-windows.json",windows)
    report={"original_main_sha256":SHA_MAIN,"exact_conversion_result_edges":len(edges),
      "primary_consumers":{hex(x):sum(int(y["next_call_target"].removeprefix("#"),16)==x for y in edges) for x in SEEDS},
      "secondary_argument_entries":len(next_seeds),"bounded_trace_states":sum(x["states"] for x in traces),
      "sink_types":dict(Counter(x["kind"] for x in all_sinks)),
      "direct_reference_counts":{hex(k):dict(v) for k,v in direct.items()},
      "verified_c6_cache_writes":len(cache_writes),"nearby_c6_reads":len(cache_reads),
      "runtime_receiver_identity_verified":False,"icon_selector_verified":False}
    dump(OUT/"summary.json",report);print(json.dumps(report,indent=2))
if __name__=="__main__":run()
