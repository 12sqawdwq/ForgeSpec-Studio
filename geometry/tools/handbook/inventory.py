"""Inventory of every numbered table in the Machinery Design Handbook (6th ed.): table number,
volume and page, part, chapter, section, title, cited standards and a proposed layer. Writes
tools/handbook/inventory.csv for review and prints coverage against data/library.

    uv run --no-project --with pymupdf python tools/handbook/inventory.py --pdf-dir /tmp/handbook
"""
import argparse, csv, re, json, unicodedata, collections, sys
from pathlib import Path
import fitz  # noqa: E402 - optional tool dependency, supplied by `uv run --with pymupdf`
HERE = Path(__file__).resolve().parent
ap = argparse.ArgumentParser(); ap.add_argument("--pdf-dir", type=Path, required=True); A = ap.parse_args()
N=lambda s: unicodedata.normalize("NFKC", re.sub("[①-⑳]","",s)).replace("\U001001b0",".").replace("⁃","-")
CAP=re.compile(r"^表\s*(\d+)-(\d+)-(\d+)")
STD=re.compile(r"(GB/T|GB/Z|GB|JB/T|JB|HG/T|YB/T|ISO|QC/T)\s*(\d+(?:\.\d+)?)(?:\s*[-—]\s*(\d{4}))?")
out={}
for v in range(1,6):
    d=fitz.open(A.pdf_dir / f"v{v}.pdf")
    toc=[(l,t.strip(),p) for l,t,p in d.get_toc() if l<=2]
    body=min(p for l,t,p in toc if l==1 and "篇" in t)
    title=""; section=""
    for i in range(body-1,len(d)):
        lines=[]
        for b in d[i].get_text("dict")["blocks"]:
            for l in b.get("lines",[]):
                t=N("".join(s["text"] for s in l["spans"])).strip()
                if t: lines.append((l["bbox"][1],l["bbox"][0],l["spans"][0]["size"],t))
        lines.sort()
        part=next((t for l,t,p in reversed(toc) if p<=i+1 and l==1),"")
        chap=next((t for l,t,p in reversed(toc) if p<=i+1 and l==2),"")
        since=[]
        pending=[]  # tables whose caption was just read: the lines below can carry "摘自 GB/T ..."
        for y,x,sz,t in lines:
            if re.fullmatch(r"\d+-\d+", t):
                continue  # page header such as 15-420
            for key, _ in pending:
                if len(out[key]["context"]) < 160:
                    out[key]["context"] = (out[key]["context"] + " " + t).strip()[:160]
                out[key]["standards"] = sorted(set(out[key]["standards"]) | {f"{a} {b}"+(f"—{c}" if c else "") for a,b,c in STD.findall(t)})
            pending = [(k, n - 1) for k, n in pending if n > 1]
            m=CAP.match(t)
            if m:
                key=f"{m[1]}-{m[2]}-{m[3]}"
                if key not in out:
                    near=" ".join([title]+since)
                    stds=sorted({f"{a} {b}"+(f"—{c}" if c else "") for a,b,c in STD.findall(near)})
                    out[key]={"table":key,"vol":v,"page":i+1,"part":part,"chapter":chap,"section":section[:60],"title":title[:90],"standards":stds,"context":""}
                    pending.append((key, 8))
                title=""; since=[]
                continue
            if 9.2<=sz<11.5 and len(t)>2 and not t.startswith("续表"): title=t; since=[]
            elif sz>=11.5 and len(t)>2: section=t; title=""; since=[]
            elif len(since)<6: since.append(t)

VENDOR_PARTS = ("第17篇", "第18篇", "第21篇", "第22篇", "第23篇")
def layer(x):
    text = x["title"] + " " + x["section"]
    if x["standards"] or "摘自" in text:
        if re.search(r"选用|选择|推荐|许用|应用|计算|系数", text):
            return "L2-L4 rule (standard)"
        return "L1 standard data"
    if re.search(r"型号|产品|机型|生产厂", text) or (x["part"].startswith(VENDOR_PARTS) and re.search(r"技术参数|性能参数|外形|安装尺寸", text)):
        return "vendor catalogue"
    if re.search(r"选用|选择|推荐|许用|应用|适用|计算|系数|设计|工艺|结构要素|最小|最大", text):
        return "L2-L5 rule (handbook practice)"
    if re.search(r"尺寸|规格|系列|公差|偏差|精度|牌号|性能|成分|参数", text):
        return "L1 data (no standard cited)"
    return "explanatory / unclassified"
done = set()
for f in (HERE.parents[1] / "forgespec_geo" / "data" / "library").glob("L*/*.json"):
    src = json.loads(f.read_text(encoding="utf-8"))["source"]
    done |= {(src["volume"], p) for p in src["pages"]}
rows = sorted(out.values(), key=lambda x: [int(n) for n in x["table"].split("-")])
with open(HERE / "inventory.csv", "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh)
    w.writerow(["table", "volume", "page", "part", "chapter", "section", "title", "standards", "context", "proposed_layer", "extracted"])
    for x in rows:
        x["layer"] = layer(x); x["extracted"] = (x["vol"], x["page"]) in done
        w.writerow([x["table"], x["vol"], x["page"], x["part"], x["chapter"], x["section"], x["title"], "; ".join(x["standards"]), x["context"], x["layer"], "yes" if x["extracted"] else ""])
c = collections.Counter(x["layer"] for x in rows)
print(len(rows), "tables;", sum(1 for x in rows if x["standards"]), "cite a standard;", sum(1 for x in rows if x["extracted"]), "extracted")
for k, n in c.most_common():
    print(f"  {n:5} {k}  (extracted {sum(1 for x in rows if x['layer']==k and x['extracted'])})")
print("distinct standards cited:", len({s.split('—')[0] for x in rows for s in x["standards"]}))
