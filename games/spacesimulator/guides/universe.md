# Universe

[Simulator quickstart](../README.md) · [Open Universe](http://127.0.0.1:8000/games/spacesimulator/universe.html)

Choose **Missions → Universe helm** to start at Saturn aboard Solstice or resume your voyage.
In [Shipyard](shipyard.md), choose **Universe** from assembly or an Earth orbital test
to start at Earth in your own ship. If you have a voyage, choose **Continue saved voyage**
or **Change ships** in Earth orbit. You can borrow Cirrus with any ship.

Choose **Navigation → Earth**, then **Pilot over Earth in Shipyard** from the helm.
Resume to fly. **Universe** takes you back with your ship’s fuel, heat, power and damage.
Choose **Continue** to return to a Shipyard flight, even during reentry or a spacewalk.
Board in orbit to take the helm. In the atmosphere or on the ground, **Recover** tows
the ship to orbit in one month. A return from another world starts at 200 km.

## Drive and dive at Glass Lake

Choose **Missions → Glass Lake** for a trip on Mars with its own local save. At the
north gate, keep the rover or choose **Race car** while stopped.

- **Sprint.** In the car, hold **W** (↑ on the pad) to start. Steer with **A/D**. At
  the brake cue, release **W** and hold **S** (↓) to stop between the flags. **Retry**
  returns you to the gate and keeps your best time. Switch back to the rover there.
- **Explore.** Drive either vehicle or tap **Guide** for an untimed trip. Choosing
  another trail, leaving the vehicle or using Guide cancels a running sprint.
- **Dive.** Stop by the lake and choose **Dive** (**B**) or **Get out** (**E**) and
  walk to the shore. Follow the lights to the lamp court. Choose **Shore** (**B**) to
  return. On foot, use **Board** (**E**) within 5 m of your parked vehicle.
- **Record a trip.** Glass Lake automatically records up to the last two minutes of
  play. Choose **Replay → Download trip.json** for a vidgen film. **New recording**
  clears the recording and starts at your current position. Download before leaving,
  reloading or restarting. Your trip save holds your position separately.
  To film the route, replace `examples/glass-lake/trip.json` with the download and run
  `vidgen render examples/glass-lake --preview` from the repository root.
  The [film example](../../../examples/glass-lake/README.md) explains camera and speed settings.

Reopen **Glass Lake** to resume, even underwater. **Restart trip** takes you back to the
north gate and clears this trip’s times, journal and greeting. **Missions** (**Esc**) returns to
the board. Your regular **Universe** voyage saves separately.

## Photograph Saturn’s grazers

1. In Saturn orbit, choose **Expedition → Follow** (**G**) to fly the Cirrus skiff.
   Leave the jets off as the grazers feed. When the brackets turn turquoise, take a
   **Photo** (**C**). Download the full PNG before your next shot or reload.
2. Name the species in **Journal**. Choose **Resume survey**, then **Next** (**N**) to
   photograph a calf. Two different behaviors also count as a pair.
3. Choose **Return to ship** and analyze the pair at the bridge or a science lab.
4. In safe orbit, advance **+500 yr** twice in **Journal**. Revisit the herd to compare
   markings across a millennium. Calendar jumps affect every settlement and freight route.

## Fly and move aboard

Follow the amber objective. Choose **Steer** or use the keyboard.

| Action | Control |
| --- | --- |
| Pitch down/up, bank, yaw | **W/S**, **A/D**, **Q/E** |
| Switch **WASD** to thrusters | **Translate** (**Z**) |
| Throttle, cut thrust | **+/−**, **X** |
| Look around, reset the view | **Arrow keys**, **Home** |
| Move up/down, brake | **R/F**, **B** |
| Pause, open the guide | **P**, **?** |

The same keys fly the Saturn skiff and city launch. Press **Z** or tap **Move**
to use **WASD** for horizontal movement. The city launch directs engine thrust
upward. Use **G** to hover before moving away from the pad.

**Aboard** engages autopilot. Drag to look, push off with **G** or use **Rooms** to reach
a gravity ring or hatch. Open **Crew** for alarms, repairs and spacewalks.

## Visit a settlement

At Saturn, open **Genesis**, scan Cinder and mine Iron spine. Fly to Mars via **Navigation**
and choose **Genesis → Found settlement**. In orbit above a settlement on Mars or Proxima b,
clear crew alarms and choose **Genesis → Visit city**.

- **On foot.** Choose **Deck → Lift to street** (**E**). Walk with **WASD** or the arrow pad
  and drag to look. Use **Find a place** for the field lab, café or hangar. Press **E** to
  enter and again to interact. **F** hides deck controls. **Ship** or **Esc** returns to orbit.
- **Rover.** Select Summit pass and tap **Guide** or drive with **WASD**. Park with **E**
  to hike. Use **+1 mo** to follow weather and ice through the seasons.
- **Wildlife.** Use the shortcuts in **Journal**. At Lantern grove, try **Night → Wildlife**
  (**N**) to frame a photo. Stop at Glass Lake to **Dive** (**B**) even in winter.
  Watch for patterns in the lights.
- **Flight.** Choose **Fly** or board at the hangar. Launch with **Orbit** (**O**) and
  choose **Land** to return. On the pad, choose **Try Cirrus → Hot vent** to see how warm
  air powers lift.

## Settle Proxima b

1. Build an orbital factory on Mars. Advance a year, then embark 12 settlers and their
   landing kit.
2. At Proxima b, found a settlement, build another factory and advance three years for
   supplies. Use **Freight** for recurring shipments.
3. Build a radio observatory and check **Radio** for a pattern. A fission plant and
   climate array can turn decades of fuel and components into a new landscape.

## Engineer a world

Select a settlement in **Genesis**. Watch construction from the deck as you advance years,
then revisit local wildlife.

- Under **Station & elevator**, build the **Spin ring** and advance to opening. Add spokes
  or build a **Space elevator** and ride it from the city.
- In **Comets, mirrors & swarm**, divert comets into a reservoir or ice ring, focus mirrors
  on the lake and route Dyson swarm power.

## Voyage saves and time

**Voyage** lets you start with a Shipyard draft or saved design. The browser autosaves one
voyage on this device. **Replace voyage** clears colonies, journal, fleet, missions and
road trips. Shipyard designs stay in the library. Time stops when you leave.

The game compresses altitude and travel time. **Skip crossing** still advances the calendar.
A tender assists launches and carries settlers and supplies. Terraforming, alien life and
technology, and the twin sunset at Proxima b are fictional.
