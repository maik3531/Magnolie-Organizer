import ast, copy, hashlib, json, pathlib, sys, types, uuid
source = pathlib.Path(sys.argv[1]).read_text()
module = ast.parse(source)
names = ('gesamtarchiv_lokales_bewahren', '_journal_anhaenge_bewahren', 'journal_restore_daten')
selected = [n for n in module.body if isinstance(n, ast.FunctionDef) and n.name in names]
assert len(selected) == 3
for node in selected:
    print(node.name, hashlib.sha256(ast.get_source_segment(source,node).encode()).hexdigest())
g = {'json': json, 'uuid': uuid, 'jetzt_ms': lambda: 0, '_': lambda x:x}
exec(compile(ast.Module(body=selected,type_ignores=[]),sys.argv[1],'exec'),g)
m = types.SimpleNamespace(**g)
exec(compile(pathlib.Path('checks.py').read_text(),'checks.py','exec'),globals())
print('PASS: 27 combinations + 3 missing-container cases + 1 nonempty-local case + 2 empty-input cases; restore transform and same-platform control')
