# English example (EXAMPLE, not a platform case)

A compact English manuscript case used to verify that heading detection, APA author
parsing, and number provenance work outside Chinese text. Every value is either in
`materials/` or absent on purpose; the references are labelled EXAMPLE and are not real.

| File | Role |
|---|---|
| `case_en.json` | minimal case: `case_id`, `language: en`, `output_contract` |
| `task.md` | English task: sections, 700–900 words, APA, ethics statement, specific limitations |
| `materials/protocol.md` | design, 42 participants (21/21), 10 g twice daily, 12 weeks, ethics approval |
| `materials/results.csv` | IL-6, TNF-α, CRP, IL-10, HbA1c and fasting glucose at baseline and week 12 with p values |
| `materials/references.md` | eight EXAMPLE references in APA form |
| `manuscript_en.md` | finished English manuscript (893 words, 5 sections, 8 references, 13 mapped claims) |
| `example_result_en.json` | `run.py`/`assemble.py` output: `status=success`, 31/31 self-checks pass（含英文专属三项） |
| `example_materials_en.json` | material index used by the run (`case_path` rewritten to a repo-relative path) |

## Reproduce

```bash
mkdir -p /tmp/c11en/work /tmp/c11en/out
cp examples_en/manuscript_en.md /tmp/c11en/work/manuscript.md
python3 scripts/run.py --input examples_en --work /tmp/c11en/work \
    --out /tmp/c11en/out --example
python3 scripts/selfcheck.py --result /tmp/c11en/out/result.json \
    --case examples_en/case_en.json --materials /tmp/c11en/work/materials.json
```

Expected: `ASSEMBLE success`, `SUMMARY pass=31 fail=0`, `references_style=apa`, and
formatted entries that keep `Zhang, L., & Wang, H.` intact (commas inside names are
not treated as author separators).
