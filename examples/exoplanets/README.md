# Two sunsets on Caelan

This silent web scene opens in orbit and cuts to a westbound drive. The
film uses the SCHU Planet Engine and the same world as
[Planet Explorer](../../games/spacesimulator/guides/exoplanets.md).

With vidgen and Chromium installed, run the preview from the repository root.

```sh
vidgen render examples/exoplanets --preview
```

Edit `seed`, `code`, `lat` and `lon` in [sunset.js](sunset.js) to film a
different location. For example, a link ending in
`?world=exo-813-b&lat=-21&lon=24` gives seed `813`, code `'b'`, latitude
`-21` and longitude `24`. The rover floats on Mirror ocean. Try code
`'b1'` for the first moon. The film generates the natural landscape
independently of any game saves.
