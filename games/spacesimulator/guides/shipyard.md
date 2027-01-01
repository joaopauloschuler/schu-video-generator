# Shipyard

[Simulator quickstart](../README.md) · [Open Shipyard](http://127.0.0.1:8000/games/spacesimulator/shipyard.html) · [Advanced craft and engineering](engineering.md)

## Build and save a ship

Choose **Missions → Shipyard** and pick a starter in **Library**. Drag blocks onto cyan
sockets or choose a part, then tap a socket. Keep up to 256 blocks connected by faces to
a command root. **Edit** lets you rotate, resize, mirror, move or inspect a block.
**Save** keeps a design on this device. **Library** imports and exports JSON blueprints.

**Creative** lets you launch with warnings. **Engineering** checks the 65,000-credit budget,
power, fuel and joint loads. Both simulate off-center thrust, fuel use, heat and damage.

Choose **Drive** to leave the ship in assembly and join the road outside Shipyard.
Your first Assembly launch can start a [voyage](universe.md) in the ship you built. Editing the draft
leaves the flying ship alone. At Earth, changing launch sites or commissioning a replacement
takes one month. Confirm a replacement only if you want to retire the current hull and its stores.

### Move a wing or branch

1. Choose a block under **Edit → Move section**. Tap adjacent blocks to adjust the selection,
   pick a pivot and choose **Lift section**.
2. Rotate with **X**, **Y** or **Z**. Hold **Shift** to reverse. Symmetry pauses during the move.
3. Tap a cyan socket or choose a cell and press **Attach**. **Esc** cancels and **Undo**
   reverses the whole move.

## Test a design

Choose a test below the preview. Both ground tests start at rest. Every launch, including
the Ion Swan round trip, uses the ship’s fuel and power. Damage and released stages persist.

**Hangar** parks the flight. **Continue** in Shipyard or on the mission board restores it
paused, even on the runway, during reentry or outside on EVA. To use the ship elsewhere,
board in orbit and choose **Universe**. In the atmosphere or after landing or crashing,
**Recover** calls a one-month tow to Earth orbit. The tow leaves damage and stores intact.

- **Test on runway.** Fly Swift at full throttle on Runway 36. Hold level until liftoff.
- **Test on launchpad.** Raise Kite’s throttle until thrust exceeds weight. Cut with **X**
  and use short burns to touch down upright below 1.5 m/s.
- **Test in orbit.** Choose **Orbit at 200 km → 100% · Circular** first. Engines and field
  start off. At 7,788 m/s gravity bends the coast into a circle. Try 0% to drop straight
  down, 90% to reenter, 110% for an ellipse or 142% to escape.

### Steer and aim

Tap for fine control or hold to turn faster. The highest numbered stage drops first.

| Action | Control |
| --- | --- |
| Pitch down/up, bank, yaw | **W/S**, **A/D**, **Q/E** |
| Switch to **Translate** | **Z** |
| Move in **Translate** or EVA | **WASD** (**W** forward), **R/F** up/down |
| Increase or decrease throttle | **+/−** |
| Brake, cut thrust, pause | **B**, **X**, **P** |

[Sailplanes](engineering.md#antigravity-and-sailplanes) start in manual flight. For velocity
tracking in Earth tests, enable **Assist**. Choose **Prograde** to face along your velocity or
**Retrograde** to face against it. The wheels track climbs and descents. Wait for **Aligned**,
then set throttle yourself. Tap the same button or steer to release. EVA, switching off
Assist or slowing below 0.5 m/s also releases the hold.

### Camera and flight path

Press **C** to cycle cameras. Even while paused, use arrows or drag to look, pinch or scroll
to zoom and press **Home** to reset. **Flyby** tracks passes from fixed points ahead.
**Ground tracking** watches liftoff and switches to Flyby at 5.5 km. In Earth tests,
**Orbital map** fills the flight window with your projected coast.

Open **Flight controls** and turn on **Motion blur** for passing scenery in
low Earth flight. Planet Explorer shares this setting. Maps, pauses and exports
stay sharp.

In **Flight path**, the white dot marks your ship and the blue ring marks 100 km. The mint
line projects a coast with no thrust or drag and the current fraction of weight canceled
by the field. It updates as you maneuver or heat runs out. With Black Swan at circular speed,
choose **Offset 50% of weight** for a parabolic escape while the field holds.

Coast speed reaches 600× in space while power and heat keep changing. Steering, thrust and
atmospheric entry restore 1×.

## Repairs, fleet and missions

- **EVA.** In orbit, choose **Systems → Simulate impact**, start **EVA**, approach within
  2.4 m and choose **Repair**. Hold **Reel in** to board.

### Manage the Earth fleet

Return to the helm in Earth orbit. If **Continue** resumes an Assembly flight, return the
ship to **Universe** first. In **Fleet**, park any other active mission to free the helm.
The voyage saves each ship with its own fuel, power, damage and flight time.

- **Commission** adds a separate hull from the current draft in orbit or airspace
  over Earth. **Loaded carrier** includes a tug ready to launch. Commissioning, either
  quick start, **Build & stow**, **Apply refit** and **Repair & refuel** each take one month.
- **Station approach.** Brake below 0.55 m/s as ports align or use **Auto-dock**. Repair
  and refuel at a station with an arm, undock or permanently weld the ships together.
  To rebuild a free orbital ship, choose **Refit in editor**, then **Fleet → Apply refit**.
- **Make flagship** puts a vessel with a working command root at the helm and parks the
  previous flagship in Fleet. Board, release attached craft and end approaches first.
  Choose **Universe** or **Continue** to pilot the new flagship.

### Fly a Shipyard mission

Choose **Missions** in the hangar. Review any transfer before launch. **Auto-fly** demonstrates
each course. **Retry** restarts the course with fuel use and damage already recorded.
**Continue** brings you back to an interrupted approach or to the specialist mission menu.

- **Kestrel.** All six approaches use your voyage ship in Earth orbit. Fit an outward
  port, a crewed command block and working RCS. The [mission board](missions.md) shows your best times.
- **Silent Flight.** Fly a sailplane over Runway 36. Rise, hover, then glide through both rings.
- **Expeditions.** Survey Titan or sample a vent on Europa with the [campaign controls](campaigns.md).
  Proxima departs from Earth and needs a landing kit and settlers from Mars or an existing colony.
  On arrival, resolve any alarm at the Universe helm.

**Your ship** and a matching draft use the same stores. Other drafts and loaners deploy
from your ship and draw 4 kW for Silent Flight or 8 kW for expeditions. Shipyard keeps its
own completion counts in the voyage alongside your campaign checkpoints.

## Save a photo or movie

Open **Studio** for a 12-second turntable or **Replay** during flight for the latest 30 seconds.
Scrub to save a clean **PNG** or export the whole clip as a silent HD movie. Keep the tab
visible during real-time export. Browsers without WebM or MP4 recording still support PNG.

Export before retrying, switching ships or leaving the flight. Close Replay and choose
**Resume** to continue.
