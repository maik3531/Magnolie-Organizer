"""Controlled execution of the exact policy-validation block from the review patch.
Run with full generator source as optional argv[1] to test the extracted block.
Profile shapes in this harness stand in for individually validated profiles.
"""
import copy, re, sys, pathlib
BEFORE = '''    policy_keys = set()
    for policy in source["policies"]:
        country, art, source_ids = policy["country"], policy["art"], policy["sources"]
        assert (country, art) not in policy_keys, (country, art)
        policy_keys.add((country, art))
        assert isinstance(source_ids, list) and source_ids and len(source_ids) == len(set(source_ids)), (country, art)
        for source_id in source_ids:
            assert identifier(source_id) and source_id in source["sources"], (country, art, source_id)
            profile = source["sources"][source_id]
            assert (profile["country"], profile["art"]) == (country, art), source_id
    return source
'''
ADDITION = '''        # Until requests carry a school-scope selector, ordered alternatives
        # must be equivalent in scope wherever they can answer the same request.
        # Disjoint regions/years and disabled candidates remain admissible.
        if art == "school-holiday":
            active = [(sid, source["sources"][sid]) for sid in source_ids
                      if source["sources"][sid]["status"] == "verified"]
            for index, (left_id, left) in enumerate(active):
                for right_id, right in active[index + 1:]:
                    if left["scope"] == right["scope"]:
                        continue
                    years = set(left["years"]) & set(right["years"])
                    regions = set(left["regions"]) & set(right["regions"])
                    national_request = not left["requiresRegion"] and not right["requiresRegion"]
                    assert not years or not (regions or national_request), (
                        country, art, left_id, right_id,
                        "Overlapping exclusive school scopes require an explicit selector")
'''
AFTER = BEFORE.replace('    return source\n', ADDITION+'    return source\n')
if len(sys.argv)>1:
    source=pathlib.Path(sys.argv[1]).read_text()
    assert BEFORE in source, 'Original policy block differs'

def compile_block(block):
    ns={'identifier':lambda v: isinstance(v,str) and re.fullmatch(r'[A-Za-z0-9._:-]{1,128}',v) is not None}
    exec('def validate(source):\n'+block,ns)
    return ns['validate']
def profile(scope='general-public-school',regions=('DE-SN',),years=(2026,2027),requires=True,status='verified',kind='school-holiday'):
    return dict(country='DE',art=kind,scope=scope,regions=list(regions),years=list(years),requiresRegion=requires,status=status)
def fixture(a,b=None):
    sources={'a':a}; policies=[dict(country='DE',art=a['art'],sources=['a'])]
    if b is not None:
        sources['b']=b
        if b['art']==a['art']: policies[0]['sources'].append('b')
        else: policies.append(dict(country='DE',art=b['art'],sources=['b']))
    return dict(sources=sources,policies=policies)
a=profile(); cases=[
 ('single',fixture(a),True),
 ('equivalent fallback',fixture(a,profile()),True),
 ('different class overlapping',fixture(a,profile('grade-9')),False),
 ('reverse priority',fixture(profile('grade-9'),a),False),
 ('partial year overlap',fixture(a,profile('grade-9',years=(2027,2028))),False),
 ('disjoint year',fixture(a,profile('grade-9',years=(2028,))),True),
 ('disjoint region',fixture(a,profile('grade-9',regions=('DE-BY',))),True),
 ('multi-region overlap',fixture(a,profile('grade-9',regions=('DE-BY','DE-SN'))),False),
 ('unverified alternative',fixture(a,profile('grade-9',status='unverified')),True),
 ('blocked alternative',fixture(a,profile('grade-9',status='blocked')),True),
 ('retired alternative',fixture(a,profile('grade-9',status='retired')),True),
 ('national request overlap',fixture(profile(requires=False,regions=()),profile('grade-9',requires=False,regions=())),False),
 ('national request even with disjoint regions',fixture(profile(requires=False),profile('grade-9',requires=False,regions=('DE-BY',))),False),
 ('national and regional disjoint',fixture(profile(requires=False,regions=()),profile('grade-9')),True),
 ('both regional overlap with optional region',fixture(profile(requires=False),profile('grade-9')),False),
 ('separate public kind',fixture(a,profile('public',kind='public-holiday')),True),
 ('public alternative unaffected',fixture(profile('a',kind='public-holiday'),profile('b',kind='public-holiday')),True),
]
for label,block in [('before',BEFORE),('after',AFTER)]:
    run=compile_block(block); passed=0
    for name,data,expected in cases:
        data=copy.deepcopy(data); original=copy.deepcopy(data)
        try: got=run(data) is data
        except AssertionError: got=False
        assert data==original
        passed+=got==expected
        print(f'{label}: {name}: {"PASS" if got==expected else "FAIL"} (accepted={got})')
    print(f'{label}: {passed}/{len(cases)}')
    if label=='after': assert passed==len(cases)
# FNV32 of exact copied policy block, to bind to connector extraction.
h=2166136261
for ch in BEFORE: h=((h^ord(ch))*16777619)&0xffffffff
print(f'policy block FNV32: {h:08x}, chars: {len(BEFORE)}')
