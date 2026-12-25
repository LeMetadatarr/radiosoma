# mediavocab objects
<!-- agent-hint
covers: the converters from stations and tracks to mediavocab objects
source: radiosoma/converters.py
generated: no
verify: python ../.github/scripts/check_examples.py
see: api.md
-->

The converters are in `radiosoma.converters`. A channel is a `Work` of the type radio. Each stream variant is a `Release` of that work.

| Function | Result |
| :--- | :--- |
| `station_to_releases(station)` | One `Release` for each variant, all with the same `Work`. A station without variants gives `[]`. |
| `station_to_release(station)` | The `Release` of the first variant. Without variants, a `Release` with an empty `uri`. |
| `song_to_work(song, station)` | A `Work` of the type music, or `None` when the title is empty |
| `recent_tracks_to_works(songs, station)` | The works of the tracks with a title, in the same order |

## Channel

The `Work` has the channel title, the country `US`, the language `en` and no runtime. `content_genres` holds the genre words in lower case, mapped to the mediavocab genres where the converter knows the word. `external_ids["soma_fm_channel_id"]` holds the channel id. `extra` holds the stream URLs, and also the description, the DJ, the listener count and the last track when the station has them.

Each `Release` has `uri`, `image`, `codec`, `container`, `bitrate`, the stream mode continuous and the fixed values `audio_channels="stereo"` and `audio_language="en"`.

## Track

The artist is one credit with the role performer. `extra` holds `played_at` (ISO 8601, UTC), `soma_fm_channel_id`, and `album` and `albumart` when the feed sends them. When the feed sends no usable date, `played_at` is the time of the conversion.

```python
from radiosoma import SomaFmStation
from radiosoma.converters import recent_tracks_to_works, station_to_releases

station = SomaFmStation({
    "id": "demo",
    "title": "Demo Channel",
    "genre": "ambient|electronic",
    "highestpls": {"format": "aac", "text": "https://example.org/demo130.pls"},
})
release = station_to_releases(station)[0]
print(release.work.title, release.work.country, release.work.content_genres)
print(release.codec, release.bitrate, release.uri)

songs = [{"title": "One", "artist": "A", "date": "1700000000"}, {"title": ""}]
for work in recent_tracks_to_works(songs, station):
    print(work.title, work.credits[0].entity.name, work.extra["played_at"])
```

```text
Demo Channel US ['ambient', 'electronic']
aac 130 https://example.org/demo130.pls
One A 2023-11-14T22:13:20+00:00
```

`radiosoma.converters.MODALITY` is `{PlaybackType.AUDIO}`.

---
[← Prev](errors.md) · [Home](index.md)
