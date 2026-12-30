# Glass Lake

This silent film follows a 16.4-second run in the Mars racer. Watch the car brake at the
lake, the survey sub signal the city and the gate light up before the cut back to shore.

From the repository root, with vidgen installed, run the following commands.

```sh
python -m playwright install chromium
vidgen render examples/glass-lake --preview
```

For your own film, choose **Missions → Glass Lake** in [Space Simulator](../../games/spacesimulator/README.md).
Choose **Replay → New recording**, make the trip, then choose **Replay → Download trip.json**.
Replace the file beside `video.yaml` and render again. The recorder keeps up to two minutes.
You can also drive the rover and get out to hike. The cinematic camera looks back at your
parked vehicle before turning to follow your gaze.

In `video.yaml`, set `duration` to the recording length for real time. Double it for half speed
or halve it for double speed. Change `camera: cinematic` to `camera: chase` for a trailing
camera. Omit `--preview` to render the 1280 × 720 film in `examples/glass-lake/output/`.
