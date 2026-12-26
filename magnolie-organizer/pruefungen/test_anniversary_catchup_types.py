"""Review #1382: actual anniversary type catalog, synthetic scheduler only."""
import ast
import sys
import unicodedata
from datetime import datetime
from pathlib import Path

def check(source, expect_loss=False):
    tree = ast.parse(Path(source).read_text(encoding="utf-8"))
    names = {"kanonischer_text", "jahrestag_typ_id", "jahrestag_typ_text",
             "_jahrestag_im_jahr", "jahrestagstext", "faellige_jahrestage"}
    nodes = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in names:
            nodes.append(node)
        elif isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in {"JT_TYPEN", "_JT_TYP_SCHLUESSEL"} for t in node.targets):
            nodes.append(node)
        elif isinstance(node, ast.For) and isinstance(node.iter, ast.Call) and isinstance(node.iter.func, ast.Attribute) and isinstance(node.iter.func.value, ast.Name) and node.iter.func.value.id == "JT_TYPEN" and node.iter.func.attr == "items":
            nodes.append(node)
    assert sum(isinstance(n, ast.FunctionDef) for n in nodes) == len(names)
    env = dict(datetime=datetime, unicodedata=unicodedata,
               _maschinen_datum=lambda x:x, _maschinen_monat_tag=lambda x:x[-5:],
               gruppen_ausschluss_pruefer=lambda _:lambda item:False,
               _=lambda x:x, ngettext=lambda one,many,n:one if n==1 else many)
    exec(compile(ast.Module(body=nodes,type_ignores=[]),str(source),"exec"),env)
    catalog = env["JT_TYPEN"]
    cases = [(alias, label) for ident,(label,de) in catalog.items() for alias in (ident,label,de)]
    cases += [("Personal milestone","Personal milestone"), ("","Anniversary")]
    bad = []
    for typ, label in cases:
        row = dict(id="fixture",name="Fixture",typ=typ,datum="--05-10")
        result = env["faellige_jahrestage"]({"jahrestage":[row]},datetime(2030,5,11,1),stunde=23)
        items = result["faellig"]
        assert len(items)==1 and items[0]["id"]=="jt-fixture-2030-0", typ
        item = items[0]
        ident = env["jahrestag_typ_id"](typ)
        head = {"birthday":"Birthday","wedding-anniversary":"Wedding anniversary"}.get(ident,"Anniversary")
        assert item["kopf"]==head, (typ,item)
        if item["titel"] != f"Fixture: {label} — 2030-05-10":
            bad.append((typ,item["titel"]))
    print(f"{len(cases)-len(bad)}/{len(cases)} type cases; mismatches: {bad}")
    if expect_loss:
        assert bad and any(typ=="death-anniversary" for typ,_ in bad) and any(typ=="Personal milestone" for typ,_ in bad)
    else:
        assert not bad

def test_past_anniversary_type():
    check(Path(__file__).resolve().parents[1]/"bin/magnolie-organizer")

if __name__=="__main__":
    check(sys.argv[1], "--expect-loss" in sys.argv[2:])
