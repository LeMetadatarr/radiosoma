# radiosoma
<!-- agent-hint
covers: what radiosoma is, how to install it and one first run
source: radiosoma/__init__.py, pyproject.toml
generated: no
verify: python ../.github/scripts/check_examples.py
see: docs/index.md
-->

radiosoma is a Python client for the public channel list and the recent-track feeds of [SomaFM](https://somafm.com). It gives each channel with its stream playlist URLs, and converts channels and tracks to [mediavocab](https://github.com/TigreGotico/mediavocab) objects. It needs no API key.

It does not play or record audio, and it does not read `.pls` playlists.

You are responsible for the terms of [SomaFM](https://somafm.com).

## Install

You need Python 3.11 or later. Give `--prerelease=allow`, because a plain install picks an old release.

```bash
uv venv
source .venv/bin/activate
uv pip install --prerelease=allow "radiosoma>=0.0.4a1"
```

To install from a clone instead:

```bash
git clone https://github.com/LeMetadatarr/radiosoma
cd radiosoma
uv venv
source .venv/bin/activate
uv pip install --prerelease=allow .
```

## Quickstart

This example answers itself with one made-up channel, so it needs no network. Remove `session=SampleSession()` to read the live list.

```python
import requests
from radiosoma import get_stations

XML = """<channels><channel id="demo">
  <title>Demo Channel</title>
  <highestpls format="aac">https://example.org/demo130.pls</highestpls>
</channel></channels>"""


class SampleSession(requests.Session):
    def get(self, url, **kwargs):
        response = requests.Response()
        response.status_code, response._content = 200, XML.encode()
        return response


for station in get_stations(session=SampleSession()):
    print(station.title, station.best_stream)
```

```text
Demo Channel https://example.org/demo130.pls
```

## Documentation

| Page | What you get there |
| :--- | :--- |
| [Documentation index](docs/index.md) | The reading order |
| [Stations and tracks](docs/api.md) | Calls, fields, errors, timeouts and sessions |
| [mediavocab objects](docs/mediavocab.md) | The converters |

## License

Apache-2.0
