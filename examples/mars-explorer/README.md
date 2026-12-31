# Mars Explorer

The SCHU Planet Engine draws the same synthetic Martian terrain from orbit down to the
rover’s wheel contacts. This silent film compresses the descent into 10.6 seconds and
cuts to the rover at 11.25 seconds.

With vidgen installed, run these commands from the repository root.

```sh
python -m playwright install chromium
vidgen render examples/mars-explorer --preview
```

Omit `--preview` for 1280 × 720 at 24 fps. Change `duration` in [video.yaml](video.yaml)
to retime both shots together. To try Olympus Caldera, change `MARS_SITES[0]` to
`MARS_SITES[1]` in [marineris.js](marineris.js). The rover starts ten metres from the
new touchdown point.
