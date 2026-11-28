#!/usr/bin/env python3
"""M41: source-qualified human-reviewed locale groups; audit native RNK and reverse references.
No runtime language enum or fallback selector is inferred from rendered text.
"""
import csv,hashlib,json,re,struct,subprocess
from collections import Counter,defaultdict
from pathlib import Path
from Scripts.resources.m34_missing_image_recovery import rows,write,dump
from Scripts.resources.m35_rdb_image_payload_inventory import ROOT,NATIVE,tree_blobs
from Scripts.resources.m9_rnk_name_tables import parse_rnk,parse_dok_header
from Scripts.resources.m9_rnk_original_rdb_audit import load_catalogs
from Scripts.resources.m16_verify_pokemon_texture_kidsobjdb import parse_kids

OUT=Path("build/m41")
# Manual review of actual accepted PNGs, pinned with original object DB and text image hashes.
# Values: BCP47 content locale, success text, SHA256(success PNG), SHA256(failure PNG).
REVIEW={
"24b83555":("ja","クリア！","4b2bca019069aca64a8b6649bdd20aa480291ccd304c00ed7f88935e95cd4e07","879f2a3cf95ea1e4d4c61a6caef77c28dd7e12435761311ea0e4d4bad3394cf2"),
"28f8bf29":("de","Geschafft!","107eb2bf0052fad63290abb51b989ea91ce31f76e177e4cc436cf360e340947e","0a8c561e00a4f35dc19f633be0724fef807348312768e184c911bfe09b086d28"),
"33020c2f":("ko","클리어!","9601202dcf15594b383f7933a7fb0b464622aaba51b9e646b7a0fc750e3748b2","556cc4585d6e15e6b87468b3b2d273d23b7f84faac41e055727d7b4b2af9a971"),
"35dfd067":("it","Ben fatto!","b3d6451a60806c951e7b33bc7c1e2dd843853e60a127927121a1db535c162fd6","6b63000571151e252f19a5f4ab6ba8a541ea31934cda4da724d26214e5d86419"),
"6c61fd52":("zh-Hant","成功囉！","7a2b5b3baddcd9107f764d1dc26f4a18d78510ea570ee8065fb42b03c6434860","1ff4c89b4fd614c9f38c2cd476982973d7e72fa198456822f5f6a95eff38e0bc"),
"90a5b54f":("zh-Hans","成功！","45026cacab0d9127340962964b95a6675f4f2be2cb8db3d8fdc0303317e2aa03","dc5272174768d8eb24916d91deba83f22fcb3c4b938da33c3d5b51d8a862ffca"),
"a11c0799":("es","¡Bien hecho!","a81811006b98d3793b8a2e8409e2ae42d42589d6522c97e24fbb855faea45225","1c70348b699c33dc98f2253853b084d8b03a84d0983a9c11bce7d28b5f6e78b8"),
"dc8f9f08":("fr","Bravo!","a4a54c56714fa6a3772529ce4e91f835e54ad5a8ac1084d445dbfff7beea9737","0c84485daaac0740bcb8976a65c23ae0b88e1d3906b86e8b4a00eea446e7fa9a"),
"dcaf5f9f":("en","You did it!","431a6f0205b8c58308477773cf4426004b8e56767449f0620c95f4f2b1e4518c","f8521cbb97690fd55b3f77ae384dca3985bce0f3370b5f1b2eeaa0859cd2c065")
}
def sha(b):return hashlib.sha256(b).hexdigest()
def git_blob(p,expected,limit=32*1024*1024):
    size=int(subprocess.check_output(["git","cat-file","-s","HEAD:"+p],text=True))
    if not 0<size<=limit:raise ValueError("source outside bounded read")
    data=subprocess.check_output(["git","show","HEAD:"+p])
    if len(data)!=size or hashlib.sha1(b"blob "+str(size).encode()+b"\0"+data).hexdigest()!=expected:
        raise ValueError("source blob mismatch")
    return data
def run():
    OUT.mkdir(parents=True,exist_ok=True)
    m40=Path("build/m40-accepted")
    m39=Path("build/m39-accepted")
    group_file=m40/"variant-db-groups.csv"
    assert sha(group_file.read_bytes())=="ba4383fac49bc8d1f5ea04a4d158302136553acd91773f2a7a897292ba3cccaa"
    group=rows(group_file);assert len(group)==441
    pngs={}
    for d,stage in [(m39,"m39"),(m40,"m40")]:
        for x in rows(d/"native-variants.csv"):
            p=Path(x["png_path"])
            assert p.is_relative_to("build/"+stage+"/decoded") and ".." not in p.parts
            p=d.joinpath(*p.parts[2:])
            assert sha(p.read_bytes())==x["png_sha256"]
            pngs[x["png_sha256"]]=p
    assert len(pngs)==420
    tracked=tree_blobs(NATIVE)
    catalogs=load_catalogs(ROOT)
    rb=defaultdict(list)
    for cat,(entries,rdx,_) in catalogs.items():
        for x in entries:rb[f"{x.name_hash:08x}"].append((cat,x,rdx))
    by_key=defaultdict(list)
    for p,b in tracked.items():
        m=re.fullmatch(r"(root|system)_(\d+)_([0-9a-f]{8})\.[^/]+",Path(p).name)
        if m and Path(p).parent.name in ("native","decoded"):
            by_key[m[1],int(m[2]),m[3],Path(p).parent.parent.name].append((p,b))
    dbs=defaultdict(list)
    for g in group:dbs[g["db_path"]].append(g)
    results=[];refs=[];rnk_strings=[];rnk_audit=[];named=[]
    for path,g in sorted(dbs.items()):
        h=re.search(r"_([0-9a-f]{8})\.",Path(path).name)[1]
        locale,caption,clear,fail=REVIEW[h]
        for label,ph in [("8000_minigame_clear",clear),("8000_minigame_failure",fail)]:
            assert sum(x["texture_name"]==label and x["png_sha256"]==ph for x in g)==1 and ph in pngs
        b=git_blob(path,tracked[path]);dbsha=sha(b)
        assert all(x["db_sha256"]==dbsha for x in g)
        head,nodes=parse_kids(b)
        for row in g:
            oid=int(row["object_oid"],16);n=nodes[oid]
            assert n["type"]==0x79991e79
            assert n["fields"][0xc8bb66da]["u32"]==int(row["g1t_hash"],16)
            assert n["fields"][0x2276fc56]["u32"]==int(row["texinfo_hash"],16)
            refs.append({**row,"reviewed_db_locale":locale,"locale_evidence":"REVIEWED_TEXT_ANCHORS_AND_EXACT_NATIVE_DB","runtime_language_enum_verified":0})
        nh=head["name_resource_hash"]
        status="NO_COMPANION_RDB_RECORD";matched=[]
        for cat,x,rdx in rb[nh]:
            c=rdx[x.fdata_index] if 0<=x.fdata_index<len(rdx) else None
            pack=c.filename if c else "data"
            files=by_key[cat,x.record_index,nh,pack]
            blobs=defaultdict(list)
            for p,sh in files:blobs[sh].append(p)
            row={"db_hash":h,"db_locale":locale,"name_resource_hash":nh,"catalog":cat,"record_index":x.record_index,
                 "type_hash":f"{x.type_hash:08x}","fdata":pack,"candidate_count":len(files),"status":"NO_UNIQUE_PAYLOAD"}
            if len(blobs)==1:
                blob,ps=next(iter(blobs.items()));p=sorted(ps)[0]
                try:
                    data=git_blob(p,blob)
                    assert len(data)==x.uncompressed_size
                    irnk,meta=parse_rnk(data)
                    row.update(status="ORIGINAL_RNK_PARSED",rnk_path=p,rnk_sha256=sha(data),entries=meta["entries"])
                    for ir in irnk:
                        for s in ir["strings"]:
                            rnk_strings.append({"db_hash":h,"db_locale":locale,"rnk_sha256":sha(data),"irnk_key":f"{ir['key']:08x}",
                                "string_offset":s["abs_offset"],"text":s["text"],"matches_texture_object_oid":int(ir["key"] in nodes)})
                    matched.append(p)
                except (OSError,ValueError,AssertionError,subprocess.CalledProcessError) as e:row.update(status="RNK_READ_OR_PARSE_FAILED",reason=str(e))
            rnk_audit.append(row)
        if matched:status="ORIGINAL_RNK_PARSED"
        elif rb[nh]:status="RDB_MATCH_PAYLOAD_UNVERIFIED"
        results.append({"db_hash":h,"db_sha256":dbsha,"db_path":path,"reviewed_db_locale":locale,
            "text_anchor":caption,"clear_png_sha256":clear,"failure_png_sha256":fail,
            "sprite_records":len(g),"original_name_resource_hash":nh,"name_resource_status":status,
            "runtime_language_enum_verified":0,"evidence_grade":"REVIEWED_TEXT_ANCHORS_AND_EXACT_NATIVE_DB"})
    assert len(results)==len({x["reviewed_db_locale"] for x in results})==9
    write(OUT/"reviewed-locale-groups.csv",results,list(results[0]))
    write(OUT/"locale-qualified-variant-links.csv",refs,list(refs[0]))
    if rnk_audit:write(OUT/"companion-rnk-audit.csv",rnk_audit,sorted({k for row in rnk_audit for k in row}))
    if rnk_strings:write(OUT/"companion-rnk-strings.csv",rnk_strings,list(rnk_strings[0]))
    # No fabricated one-to-one mapping for absent locale/texture combinations.
    unique={(g["texinfo_hash"],g["record_index"]) for g in group}
    by_locale=defaultdict(set)
    for g in refs:by_locale[g["reviewed_db_locale"]].add((g["texinfo_hash"],g["record_index"]))
    missing=[{"locale":l,"texinfo_hash":th,"record_index":i,"status":"NO_LINK_IN_THIS_ORIGINAL_DB;FALLBACK_UNPROVEN"} for l,have in sorted(by_locale.items()) for th,i in sorted(unique-have)]
    write(OUT/"missing-locale-links.csv",missing,["locale","texinfo_hash","record_index","status"])
    summary={"reviewed_db_locales":9,"unique_png_contents":420,"unique_variants":426,"locale_qualified_links":len(refs),
        "missing_locale_sprite_links":len(missing),"companion_rnk_status":dict(Counter(x["name_resource_status"] for x in results)),
        "companion_rnk_strings":len(rnk_strings),"runtime_language_enum_verified":0,"fallback_selector_verified":False}
    dump(OUT/"summary.json",summary);print(json.dumps(summary,ensure_ascii=False,indent=2))
if __name__=="__main__":run()
