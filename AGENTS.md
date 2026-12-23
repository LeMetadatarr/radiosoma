# AGENTS.md

radiosoma is a client for the SomaFM channel list and recent-track feeds.

| Path | Content |
| :--- | :--- |
| `radiosoma/__init__.py` | XML parsing, stations and the two calls |
| `radiosoma/transport.py` | the default session |
| `radiosoma/converters.py` | mediavocab converters |
| `docs/` | user documentation |

## Commands

```bash
uv venv
source .venv/bin/activate
uv pip install --prerelease=allow -e ".[test]"
pytest test/ -q
git clone https://github.com/LeMetadatarr/.github ../.github  # once
python ../.github/scripts/check_examples.py
```

The checker runs the Python examples of the README and the docs without network. An example gives its own session with made-up XML.

## Rules

- Do not edit `version.py`.
- When you change a station property or a converter, change `docs/`.
