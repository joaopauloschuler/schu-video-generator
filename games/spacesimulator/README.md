# schu-space-simulator

Fly from Runway 36 to Kestrel, build a ship or explore a settlement on Mars.

## Start the simulator

From the repository root, run

```sh
python -m http.server 8000 --bind 127.0.0.1
```

Open [the simulator](http://127.0.0.1:8000/games/spacesimulator/) in a WebGL 2 browser.
The game loads Three.js and vidgen modules locally from this repository.

The mission board shows your ship, orbit and stores. Choose **Continue** for an active flight,
drive or expedition, or open **Shipyard** to build a ship. A first mission launch
saves Solstice in Earth orbit. [Planet Explorer](guides/mars-explorer.md) uses the
same ship and offers a flight when you request another world.

Choose **Runway to Kestrel → Launch** and hold **+** for full power. At **80 m/s**, hold **S** to lift off.
Use **Q/E** to steer, **W** to lower the nose and **A/D** to bank. At **150 km**, hold **Space** to level.
In orbit, press **Z** for Translate. Move with **WASD**, rise or descend with **R/F** and
brake with **B**. Fly through both gates and hold **Space** to align with Port 03.

Press **P** to pause and see controls or **M** to choose a mission. Touch controls work too.
You can also open [Shipyard](http://127.0.0.1:8000/games/spacesimulator/shipyard.html)
or [Universe](http://127.0.0.1:8000/games/spacesimulator/universe.html) directly.

## Player guides

- [Planet Explorer](guides/mars-explorer.md) — Drive on solid worlds or fly through the giant planets’ cloud layers.
- [World roads](guides/mars-explorer.md#world-roads) — Drive between cities or take a W1 lap around a rocky planet or moon.
- [Earth to the Moon and back](guides/moon-trip.md) — Drive to the airport, launch, race and dive.
- [Flight and docking](guides/flight.md) — Launch, approach, landing and replay.
- [Missions and Expedition](guides/missions.md) — Individual challenges and the five-leg route.
- [Campaigns](guides/campaigns.md) — The Moon, Mars, Europa, Titan and Interstellar.
- [Shipyard](guides/shipyard.md) — Build, test and save ships.
- [Shipyard engineering](guides/engineering.md) — Advanced craft, gravity and heat recovery.
- [Universe](guides/universe.md) — Voyages, wildlife, cities and colonies.

## Tests

From the repository root, run `node --test games/spacesimulator/*.test.mjs`.
