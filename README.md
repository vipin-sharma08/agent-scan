# agentscan

Work in progress. See CLAUDE.md.

## Run on Windows
```
python -m venv .venv
.venv\Scripts\activate
pip install -e .[dev]
pytest
agentscan check https://example-store.com
agentscan scan data\pilot.csv
```
