# Contributing

This is a private, personalized tracker. The safest changes are configuration-only:

- Add or re-tier employers in `config/companies.json` (`tier` 1, 2 or 3, plus a one-line `reason`).
- Add verified career sites in `config/sources.json`. For a Workday URL like
  `https://pg.wd5.myworkdayjobs.com/en-US/1000/job/...`, the entry is
  `{"company": "Procter & Gamble", "host": "pg.wd5.myworkdayjobs.com", "tenant": "pg", "site": "1000"}`.
  Once a company has a working source, remove its `"manual": true` flag.
- Adjust role or location rules in `tracker/normalize.py`, with tests in `tests/`.

Run the checks before committing:

```bash
python -m unittest discover -s tests -v
```

```bash
python -m tracker.cli update
```

Do not commit tokens, cookies, resumes, or personal application records.
