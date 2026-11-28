"""Bounded read-only hardware-breakpoint witness for M33. Run inside guest ARM64 GDB."""
import gdb,hashlib,json,shlex,struct
from pathlib import Path
S=None
IDS={6,101,302,532,1291}
def reg(name):return int(gdb.parse_and_eval("$"+name))
def read(addr,n):
    if addr<=0:raise ValueError("null guest pointer")
    return bytes(gdb.selected_inferior().read_memory(addr,n))
def u64(addr):return struct.unpack("<Q",read(addr,8))[0]
def h(v):return hex(v)
class Point(gdb.Breakpoint):
    def __init__(self,s,label,site):
        self.s=s;self.label=label;self.pc=s.base+int(site["rva"],16);self.op=site["opcode_le"]
        super().__init__("*"+h(self.pc),type=gdb.BP_HARDWARE_BREAKPOINT,internal=True)
        self.silent=True
    def stop(self):
        s=self.s
        if not s.active:return False
        s.hits+=1
        try:
            pc=reg("pc");op=read(pc,4).hex()
            if pc!=self.pc or op!=self.op:raise ValueError("guest opcode mismatch")
            t=gdb.selected_thread();thread=list(t.ptid) if t else []
            if not thread:raise ValueError("missing thread")
            e={"event":self.label,"pc":h(pc),"opcode_le":op,"thread":thread}
            if self.label in ("v1","v2","property"):
                obj=reg("x0")
                slot=0x38 if self.label=="v1" else 0x30 if self.label=="v2" else 0x18
                target=reg("x2" if s.mode=="wrapper" and self.label=="v2" else "x8")
                iid=(reg("x19") if s.mode=="wrapper" else reg("x20"))&0xffff if self.label=="v1" else reg("x1")&0xffff
                if self.label!="property" and iid not in IDS:return False
                vt=u64(obj)
                e.update(item_id=iid,object=h(obj),vtable=h(vt),target=h(target),slot_target=h(u64(vt+slot)),target_code_hex=read(target,128).hex())
                s.last[tuple(thread)]=iid
            elif self.label in ("v1_return","v2_return"):
                if tuple(thread) not in s.last:return False
                obj=reg("x0");e["returned_object"]=h(obj)
                if self.label=="v2_return":e["record_ptr"]=h(u64(obj+8)) if obj else None
            elif self.label=="record":
                iid=reg("x20")&0xffff
                if iid not in IDS:return False
                ptr=reg("x8");e.update(item_id=iid,record_ptr=h(ptr),record_hex=read(ptr,68).hex())
            s.seq+=1;e["seq"]=s.seq;s.write(e)
        except Exception as ex:
            # Stop instead of emitting a misleading event if source or guest read fails.
            gdb.write("M33 stopped: "+str(ex)+"\n");s.close();return True
        finally:
            if s.active and (s.hits>=s.max_hits or s.seq>=s.max_events):s.close()
        return False
class Session:
    def __init__(self,base,plan,mode,output,max_hits):
        self.base=base;self.mode=mode;self.max_hits=max_hits;self.max_events=500;self.hits=0;self.seq=0;self.active=True;self.points=[];self.last={}
        self.fp=Path(output).open("x",encoding="utf-8",buffering=1)
        self.write({"schema":"M33_RUNTIME_V1","event":"session","base":h(base),"mode":mode,"main_sha256":plan["main_sha256"],"item_sha256":plan["item_sha256"],"guest_whole_image_identity_verified":False})
        try:
            for label,site in plan["modes"][mode].items():
                pc=base+int(site["rva"],16)
                if read(pc,4).hex()!=site["opcode_le"]:raise ValueError("guest opcode mismatch at "+h(pc))
                self.points.append(Point(self,label,site))
        except Exception:self.close();raise
    def write(self,e):self.fp.write(json.dumps(e)+"\n");self.fp.flush()
    def close(self):
        if not self.active:return
        self.active=False
        for p in self.points:p.enabled=False
        self.fp.close();gdb.write(f"M33: {self.hits} hits, {self.seq} retained observations\n")
class Start(gdb.Command):
    def __init__(self):super().__init__("pokopia-m33-start",gdb.COMMAND_USER)
    def invoke(self,args,from_tty):
        global S
        a=shlex.split(args)
        if len(a)!=5:raise gdb.GdbError("usage: pokopia-m33-start MAIN_BASE plan.json wrapper|loop_a|loop_b|kids output.jsonl max_hits")
        base=int(a[0],0);limit=int(a[4])
        if base<=0 or base%4096 or not 1<=limit<=30000:raise gdb.GdbError("invalid base/limit")
        plan=json.loads(Path(a[1]).read_text(encoding="utf-8"))
        if plan["schema"]!="M33_PLAN_V1" or a[2] not in plan["modes"]:raise gdb.GdbError("invalid plan or mode")
        if S:S.close()
        S=Session(base,plan,a[2],a[3],limit)
class Stop(gdb.Command):
    def __init__(self):super().__init__("pokopia-m33-stop",gdb.COMMAND_USER)
    def invoke(self,args,from_tty):
        if S:S.close()
Start();Stop()
