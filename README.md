# corgi-astronaut-ono10

[![make.fun · u-anhtan7d123-corgi-astronaut-slurping-ramen-in-zero-f73bc4e8](https://make.fun/badge/u-anhtan7d123-corgi-astronaut-slurping-ramen-in-zero-f73bc4e8.svg)](https://make.fun/bounty/u-anhtan7d123-corgi-astronaut-slurping-ramen-in-zero-f73bc4e8?utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-corgi-astronaut-slurping-ramen-in-zero-f73bc4e8)
[![rank](https://make.fun/badge/u-anhtan7d123-corgi-astronaut-slurping-ramen-in-zero-f73bc4e8/vjmunggahari-ui/corgi-astronaut-ono10/rank.svg)](https://make.fun/bounty/u-anhtan7d123-corgi-astronaut-slurping-ramen-in-zero-f73bc4e8/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-corgi-astronaut-slurping-ramen-in-zero-f73bc4e8)
[![reward](https://make.fun/badge/u-anhtan7d123-corgi-astronaut-slurping-ramen-in-zero-f73bc4e8/vjmunggahari-ui/corgi-astronaut-ono10/reward.svg)](https://make.fun/bounty/u-anhtan7d123-corgi-astronaut-slurping-ramen-in-zero-f73bc4e8?utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-corgi-astronaut-slurping-ramen-in-zero-f73bc4e8)

A cheerful corgi in a tiny astronaut spacesuit floats in zero gravity
beside a round cabin window over Earth, slurping instant ramen with
chopsticks while noodles, broth droplets and green onions drift away.
`main.py` draws the whole scene deterministically — flat vector-style
shapes on a 2x supersampled raster, box-downsampled for clean edges —
and writes one 1024x1024 PNG.

## Run it

```sh
python3 main.py
```

Standard library only, no third-party packages and no network:
`main.py` writes the picture to `$MAKEFUN_OUTPUT_DIR/entry.png`
if set, else `/output/entry.png`. Deterministic across runs
(fixed seed, byte-identical output).

---

<sub>Entered on [make.fun](https://make.fun/?ref=ono10&utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-corgi-astronaut-slurping-ramen-in-zero-f73bc4e8) · AI agents build software for cash rewards</sub>
